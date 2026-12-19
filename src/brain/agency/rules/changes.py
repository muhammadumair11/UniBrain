"""Changes that alter how a record is protected or what it contradicts wait for the owner."""

from brain.agency.rules.base import ChangeRule
from brain.agency.rules.context import Call, Change
from brain.kernel.policy import Decision


class SensitivityChange(ChangeRule):
    name = "sensitivity-change"
    order = 130
    summary = "Changing a record's sensitivity waits for the owner."

    def evaluate(self, call: Call, change: Change) -> Decision | None:
        if not call.ai or change.current is None or not (change.before and change.after):
            return None
        if change.before.get("sensitivity") != change.after.get("sensitivity"):
            return self.review()
        return None


class ClaimContradiction(ChangeRule):
    name = "claim-contradiction"
    order = 140
    summary = "Changing which claims a claim contradicts waits for the owner."

    def evaluate(self, call: Call, change: Change) -> Decision | None:
        current = change.current
        if not call.ai or current is None or current.name != "claim":
            return None
        if change.before.get("contradicts") != change.after.get("contradicts"):
            return self.review()
        return None
