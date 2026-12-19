"""Managed original bytes and sensitivity cannot drift through ordinary field edits."""

from brain.agency.rules.base import ChangeRule
from brain.agency.rules.context import Call, Change
from brain.kernel.policy import Decision


class ManagedOriginal(ChangeRule):
    name = "managed-document-original"
    order = 125
    summary = "Managed document original identity and protection change through asset operations."

    def evaluate(self, call: Call, change: Change) -> Decision | None:
        before, after = change.before, change.after
        if not before.get("asset") or not after or call.op == "undo":
            return None
        if before.get("file") != after.get("file"):
            return self.refuse(
                "Register a new document edition instead of replacing its original file."
            )
        if before.get("sensitivity") != after.get("sensitivity"):
            return self.refuse("Asset sensitivity requires a reviewed encrypted-file migration.")
        if before.get("use_limits") != after.get("use_limits"):
            return self.refuse("Asset purpose limits require a migration of its derived text too.")
        old, new = before["asset"], after.get("asset", {})
        if not isinstance(old, dict) or not isinstance(new, dict):
            return self.refuse("Managed asset metadata must remain a valid map.")
        if any(
            old.get(key) != new.get(key)
            for key in (
                "digest",
                "size",
                "encrypted",
                "filename",
                "media_type",
                "plaintext_digest",
                "plaintext_size",
            )
        ):
            return self.refuse(
                "The original asset identity is immutable; import a successor edition."
            )
        return None
