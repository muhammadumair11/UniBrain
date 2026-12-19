"""Renames edit every linking note, so restricted or untyped targets are refused."""

from brain.agency.rules.base import ChangeRule
from brain.agency.rules.context import Call, Change
from brain.kernel.access.purpose import denied
from brain.kernel.policy import Decision


class UntypedRename(ChangeRule):
    name = "untyped-rename"
    order = 50
    summary = "An AI rename may not also edit an untyped note."

    def evaluate(self, call: Call, change: Change) -> Decision | None:
        if call.ai and change.current is None and call.op == "rename":
            return self.refuse("An AI rename would also edit an untyped note.")
        return None


class RestrictedRename(ChangeRule):
    name = "restricted-rename"
    order = 55
    summary = "An AI rename may not also edit a confidential, secret or use-limited record."

    def evaluate(self, call: Call, change: Change) -> Decision | None:
        current = change.current
        if not call.ai or current is None or call.op != "rename":
            return None
        fields = change.fields
        level = fields.get("sensitivity", current.sensitivity_default.value)
        if level in ("confidential", "secret") or denied(fields.get("use_limits"), None):
            return self.refuse("An AI rename would also edit a restricted record.")
        return None


class AreaRename(ChangeRule):
    name = "area-rename"
    order = 150
    summary = "Renaming an area changes delegation and grant scopes, so it waits for the owner."

    def evaluate(self, call: Call, change: Change) -> Decision | None:
        current = change.current
        if not call.ai or current is None or current.name != "area":
            return None
        if call.op == "rename" or call.details.get("field") == "title":
            return self.review()
        return None
