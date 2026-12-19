"""Run the write-policy rules in the order today's decisions depend on.

1. Call rules (the role) judge the whole call; then the constitution loads.
2. Change rules judge each file in turn; the first refusal stops the call.
3. Delegation judges the call with every touched area.
4. Routing (submit only): draft or paused sessions force review; a grant may lower review.

The rule lists are explicit tuples, never discovered, so a missing module cannot quietly turn
a review into an automatic write.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brain.agency import policy
from brain.agency.rules.assets import ManagedOriginal
from brain.agency.rules.base import ChangeRule
from brain.agency.rules.changes import ClaimContradiction, SensitivityChange
from brain.agency.rules.context import Call, Change, open_call, read_change
from brain.agency.rules.delegation import DelegationLevel
from brain.agency.rules.grant import ScopedGrant
from brain.agency.rules.red_lines import RedLines
from brain.agency.rules.rename import AreaRename, RestrictedRename, UntypedRename
from brain.agency.rules.roles import CriticRole, RoleAllowsOperation
from brain.agency.rules.routing import CV_FACT, TYPE_RULES, TypeRouting
from brain.agency.rules.safeguards import HEALTH_REVIEW, OwnerSafeguards, SelfSafeguards
from brain.agency.rules.schema import SchemaStillValid
from brain.agency.rules.staging import DraftOrPausedForcesReview
from brain.history.changelog import FileChange
from brain.index.store import Index
from brain.kernel.context import RequestContext
from brain.kernel.policy import Decision, describe, is_ai, ordered, strictest
from brain.kernel.types import Registry, TypeDef

CALL_RULES = (RoleAllowsOperation(),)
CHANGE_RULES: tuple[ChangeRule, ...] = ordered(
    (
        SchemaStillValid(),
        RedLines(),
        OwnerSafeguards(),
        UntypedRename(),
        RestrictedRename(),
        TypeRouting(),
        SelfSafeguards(),
        ManagedOriginal(),
        SensitivityChange(),
        ClaimContradiction(),
        AreaRename(),
        CriticRole(),
    )
)
DELEGATION = DelegationLevel()
STAGING = DraftOrPausedForcesReview()
GRANT = ScopedGrant()


@dataclass
class Verdict:
    review: bool
    level: int | None
    areas: set[str]
    decisions: list[Decision] = field(default_factory=list)


def _settle(found: list[Decision], decisions: list[Decision]) -> None:
    found.extend(decisions)
    if decisions and decisions[-1].refuse:
        raise policy.PolicyError(decisions[-1].reason)


def _judge(call: Call, change: Change) -> list[Decision]:
    return strictest(CHANGE_RULES, lambda rule: rule.evaluate(call, change))


def check(
    index: Index,
    *,
    op: str,
    by: str,
    files: list[FileChange],
    details: dict[str, Any],
    typedef: TypeDef | None = None,
    registry: Registry | None = None,
) -> Verdict:
    """Refuse (``PolicyError``) or say whether the change needs review, and at which level.

    Records the safeguards' review reasons in ``details``, as approval and grants rely on them.
    """
    root = index.root
    call = open_call(index, op, by, details, typedef, registry)
    found: list[Decision] = []
    _settle(found, strictest(CALL_RULES, lambda rule: rule.evaluate(call)))
    call.clauses = policy.constitution_rules(root, call.catalog)
    for file in files:
        change = read_change(call, file)
        call.areas.update(change.scope)
        _settle(found, _judge(call, change))
    if not call.ai:
        return Verdict(False, None, call.areas, found)
    delegated = DELEGATION.evaluate(call)
    if delegated is not None:
        _settle(found, [delegated])
    if call.review_reasons:
        details["review_reasons"] = sorted(call.review_reasons)
    review = any(decision.review for decision in found)
    return Verdict(review, delegated.level if delegated else None, call.areas, found)


def route(  # noqa: PLR0913
    root: Path,
    *,
    op: str,
    by: str,
    files: list[FileChange],
    details: dict[str, Any],
    review: bool,
    force_review: bool,
    context: RequestContext,
) -> tuple[bool, bool, dict[str, Any]]:
    """Apply the session's draft or pause, then any matching grant. Returns new details."""
    if (
        HEALTH_REVIEW in details.get("review_reasons", ())
        or STAGING.evaluate(by, context) is not None
    ):
        force_review = True
    if review and not force_review and is_ai(by):
        granted = GRANT.evaluate(root, op, by, files, details, context)
        if granted is not None:
            review = False
            details = {
                **details,
                "permission_grant": granted[1]["id"],
                "approval_channel": "owner-delegated-scope",
            }
    return review, force_review, details


def rules() -> list[dict[str, Any]]:
    """Every rule in evaluation order, with what it decides, for explanations and the matrix."""
    stages = (
        ("call", CALL_RULES),
        ("change", CHANGE_RULES),
        ("type", TYPE_RULES),
        ("type", (CV_FACT,)),
        ("call", (DELEGATION,)),
        ("routing", (STAGING, GRANT)),
    )
    return [{"stage": stage} | item for stage, group in stages for item in describe(group)]
