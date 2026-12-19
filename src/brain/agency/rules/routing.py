"""Routing by record type: the first matching rule decides whether an AI write applies or asks.

This is a first-match chain, not a strictest one: under field autonomy the field rule answers
before the type's configured policy is consulted.
"""

from __future__ import annotations

from dataclasses import dataclass

from brain.agency.policy import ALIASES
from brain.agency.rules.base import ChangeRule, Rule
from brain.agency.rules.context import Call, Change
from brain.kernel import settings
from brain.kernel.policy import Decision, first_match, is_trusted
from brain.kernel.types import Layer, PolicyAction, TypeDef

# Model-layer types an AI may still only propose under field autonomy.
QUEUE_ONLY = frozenset({"pattern"})
CV_FIELDS = frozenset(
    {
        "type",
        "title",
        "name",
        "location",
        "languages",
        "tags",
        "sensitivity",
        "id",
        "created",
        "updated",
        "source",
        "type_version",
    }
)


@dataclass(frozen=True)
class Facts:
    typedef: TypeDef
    operation: str
    by: str
    autonomy: str
    privacy: str

    @property
    def configured(self) -> PolicyAction:
        return self.typedef.policy.get(self.operation, PolicyAction.REVIEW)


class TypeRule(Rule):
    def evaluate(self, facts: Facts) -> Decision | None:
        raise NotImplementedError


class OwnerOrImportApplies(TypeRule):
    name, order = "owner-or-import-applies", 10
    summary = "The owner and imports apply directly."

    def evaluate(self, facts: Facts) -> Decision | None:
        return self.apply() if is_trusted(facts.by) else None


class ConfirmationOps(TypeRule):
    name, order = "confirmation-ops", 15
    summary = "Operations the type marks for confirmation wait for the owner."

    def evaluate(self, facts: Facts) -> Decision | None:
        return self.review() if facts.operation in facts.typedef.confirmation_ops else None


class AgencyLayerNeedsReview(TypeRule):
    name, order = "agency-layer", 20
    summary = "Agency records (roles, views, the constitution) wait for the owner."

    def evaluate(self, facts: Facts) -> Decision | None:
        return self.review() if facts.typedef.layer is Layer.AGENCY else None


class SeatNeedsReview(TypeRule):
    name, order = "seat", 25
    summary = "The seat (values, aspirations, the constitution) waits for the owner."

    def evaluate(self, facts: Facts) -> Decision | None:
        return self.review() if facts.typedef.seat else None


class StrictPrivacyPeople(TypeRule):
    name, order = "strict-privacy-people", 30
    summary = "Under strict privacy, AI changes to people wait for the owner."

    def evaluate(self, facts: Facts) -> Decision | None:
        strict_person = facts.privacy == "strict" and facts.typedef.name == "person"
        return self.review() if strict_person else None


class FieldAutonomy(TypeRule):
    name, order = "field-autonomy", 40
    summary = "Under field autonomy AI writes apply, except deletes and patterns."

    def evaluate(self, facts: Facts) -> Decision | None:
        if facts.autonomy != "field":
            return None
        if facts.operation == "delete" or facts.typedef.name in QUEUE_ONLY:
            return self.review("Deletes and patterns wait for the owner even under field autonomy.")
        return self.apply()


class ModelLayerReview(TypeRule):
    name, order = "model-layer", 50
    summary = "Under review autonomy, AI writes to model-layer records wait for the owner."

    def evaluate(self, facts: Facts) -> Decision | None:
        if facts.configured is PolicyAction.APPLY and facts.typedef.layer is Layer.MODEL:
            return self.review()
        return None


class ConfiguredPolicy(TypeRule):
    name, order = "type-policy", 60
    summary = "Otherwise the type's own policy for the operation decides."

    def evaluate(self, facts: Facts) -> Decision | None:
        if facts.configured is PolicyAction.APPLY:
            return self.apply()
        return self.review()


TYPE_RULES: tuple[TypeRule, ...] = (
    OwnerOrImportApplies(),
    ConfirmationOps(),
    AgencyLayerNeedsReview(),
    SeatNeedsReview(),
    StrictPrivacyPeople(),
    FieldAutonomy(),
    ModelLayerReview(),
    ConfiguredPolicy(),
)


def route(facts: Facts) -> Decision:
    decision = first_match(TYPE_RULES, lambda rule: rule.evaluate(facts))
    assert decision is not None  # the configured policy always answers
    return decision


def decide(
    typedef: TypeDef, op: str, by: str, *, autonomy: str = "review", privacy: str = "open"
) -> PolicyAction:
    """The type routing alone, as the permissions matrix shows it."""
    facts = Facts(typedef, ALIASES.get(op, op), by, autonomy, privacy)
    return PolicyAction.REVIEW if route(facts).review else PolicyAction.APPLY


class CvFactIntake(Rule):
    name, order = "cv-fact-intake", 65
    summary = (
        "Under field autonomy, a new public or personal profile fact quoted from the supplied CV "
        "may apply without asking."
    )

    def matches(self, call: Call, change: Change) -> bool:
        after = change.after
        return (
            call.details.get("cv_intake") is True
            and change.file.before is None
            and change.file.path in call.details.get("cv_evidence", {})
            and change.current is not None
            and change.current.name == "profile"
            and after.keys() <= CV_FIELDS
            and after.get("sensitivity", "personal") in {"public", "personal"}
        )


CV_FACT = CvFactIntake()


class TypeRouting(ChangeRule):
    name, order = "type-routing", 60
    summary = "Each record type routes AI writes by layer, seat, privacy and autonomy."

    def evaluate(self, call: Call, change: Change) -> Decision | None:
        if not call.ai or change.current is None:
            return None
        facts = Facts(
            change.current,
            call.operation,
            call.by,
            settings.autonomy(call.root),
            settings.privacy(call.root),
        )
        decision = route(facts)
        if (
            decision.review
            and CV_FACT.matches(call, change)
            and settings.autonomy(call.root) == "field"
        ):
            return CV_FACT.apply()
        return decision
