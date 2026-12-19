"""Self-understanding safeguards: evidence, wording and owner decisions about the owner."""

import datetime as dt

from brain.agency import safeguards
from brain.agency.policy import PolicyError
from brain.agency.rules.base import ChangeRule
from brain.agency.rules.context import Call, Change
from brain.kernel.notes.health import health_entry
from brain.kernel.policy import Decision


class OwnerSafeguards(ChangeRule):
    name = "owner-safeguards"
    order = 40
    summary = "Owner writes still follow the evidence and wording rules for self-records."

    def evaluate(self, call: Call, change: Change) -> Decision | None:
        typedef = call.typedef
        if call.ai or typedef is None or change.after.get("type") != typedef.name:
            return None
        try:
            safeguards.validate_change(
                call.root,
                call.catalog,
                change.file.path,
                change.before,
                change.after,
                layer=typedef.layer,
                ai=False,
                on=dt.date.today(),
            )
        except PolicyError as exc:
            return self.refuse(str(exc))
        return None


HEALTH_REVIEW = "health-entry"


def _health_entry(change: Change) -> bool:
    return health_entry(change.before, change.file.before or "") or health_entry(
        change.after, change.file.after or ""
    )


class SelfSafeguards(ChangeRule):
    name = "self-safeguards"
    order = 120
    summary = (
        "AI statements about the owner need readable evidence and neutral wording; naming, "
        "vetoing or standing changes wait for the owner."
    )

    def evaluate(self, call: Call, change: Change) -> Decision | None:
        if not call.ai or change.current is None:
            return None
        try:
            needs_decision = safeguards.validate_change(
                call.root,
                call.catalog,
                change.file.path,
                change.before,
                change.after,
                layer=change.current.layer,
                ai=True,
                on=dt.date.today(),
                review_reasons=call.review_reasons,
            )
        except PolicyError as exc:
            return self.refuse(str(exc))
        if _health_entry(change):
            call.review_reasons.add(HEALTH_REVIEW)
            needs_decision = True
        return self.review() if needs_decision else None
