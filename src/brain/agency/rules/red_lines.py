"""Constitution red lines refuse an operation outright, for the AI or for everyone."""

from brain.agency import policy
from brain.agency.rules.base import ChangeRule
from brain.agency.rules.context import Call, Change
from brain.kernel.policy import Decision


class RedLines(ChangeRule):
    name = "red-lines"
    order = 30
    summary = "Constitution clauses refuse matching operations by type, field, area and actor."

    def evaluate(self, call: Call, change: Change) -> Decision | None:
        actor = "ai" if call.ai else "owner"
        # A rename is checked as itself and as the field update it performs.
        for op in dict.fromkeys((call.op, call.operation)):
            found = policy.red_line(
                call.clauses, op, change.fields, change.scope, actor, call.details.get("field")
            )
            if found is not None:
                return self.refuse(found)
        return None
