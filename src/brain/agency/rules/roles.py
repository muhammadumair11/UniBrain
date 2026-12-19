"""Session roles limit the operations an AI may perform; the critic only adds against-claims."""

from brain.agency import policy
from brain.agency.rules.base import CallRule, ChangeRule
from brain.agency.rules.context import Call, Change
from brain.kernel.policy import Decision


class RoleAllowsOperation(CallRule):
    name = "role-allows-operation"
    order = 10
    summary = "An active role refuses operations outside its allowed list."

    def evaluate(self, call: Call) -> Decision | None:
        if call.role and call.operation not in call.role_config["allowed_ops"]:
            return self.refuse(f"Role {call.role!r} does not allow {call.operation}.")
        return None


class CriticRole(ChangeRule):
    name = "critic-role"
    order = 160
    summary = "The critic may only create against-claims that challenge a readable claim."

    def evaluate(self, call: Call, change: Change) -> Decision | None:
        current = change.current
        if not call.ai or current is None or call.role != "critic":
            return None
        after = change.after
        targets = policy.related(call.catalog, after, change.file.path, "challenges")
        if (
            current.name != "claim"
            or after.get("stance") != "against"
            or not targets
            or any(not policy.public_claim(call.root, call.catalog, path) for path in targets)
        ):
            return self.refuse(
                "The critic must create an against claim linked to a readable claim by challenges."
            )
        return None
