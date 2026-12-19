"""A change may not introduce schema errors or name a record type that no longer exists."""

from brain.agency.rules.base import ChangeRule
from brain.agency.rules.context import Call, Change
from brain.history.changelog import find_change
from brain.kernel.notes.conversion import convert_note
from brain.kernel.notes.note import Note
from brain.kernel.notes.version import upgrade_note
from brain.kernel.policy import Decision
from brain.kernel.types.migrate import compatible
from brain.kernel.validation import errors, validate
from brain.secrets.notes import valid_frame


class SchemaStillValid(ChangeRule):
    name = "schema-still-valid"
    order = 20
    summary = "A record keeps matching its type; new schema errors or unknown types are refused."

    def evaluate(self, call: Call, change: Change) -> Decision | None:
        after = change.after
        if not after.get("type") or not change.file.path.endswith(".md"):
            return None
        if after.get("encrypted") is True:
            if valid_frame(Note.parse(change.file.after or "")):
                return None  # The creator validates plaintext before sealing its routing stub.
            return self.refuse("The encrypted note frame is invalid; prepare it again.")
        registry = call.types()
        if after["type"] not in registry.types:
            return self.refuse("A record type changed or disappeared; prepare a fresh change.")
        if _exact_reversal(call, change):
            return None
        if not _still_valid(call, change):
            return self.refuse("Migration changed or became unsafe. Prepare a fresh proposal.")
        previous = {(i.code, i.field, i.message) for i in errors(validate(change.before, registry))}
        if any(
            (i.code, i.field, i.message) not in previous for i in errors(validate(after, registry))
        ):
            return self.refuse("The change no longer matches its record schema; prepare it again.")
        return None


def _exact_reversal(call: Call, change: Change) -> bool:
    identifier = call.details.get("undoes")
    if call.op != "undo" or not isinstance(identifier, str):
        return False
    original = find_change(call.root, identifier)
    if not original or not original.details.get("migration"):
        return False
    return any(
        item.path == change.file.path
        and item.before == change.file.after
        and item.after == change.file.before
        for item in original.files
    )


def _still_valid(call: Call, change: Change) -> bool:
    info = call.details.get("migration")
    if not info or call.op == "undo":
        return True
    typedef = call.types()[change.after["type"]]
    try:
        if isinstance(info, dict):
            level = change.before.get("sensitivity", typedef.sensitivity_default.value)
            if level not in ("personal", "public") or change.before.get("use_limits"):
                return False
            build = convert_note if info.get("convert") else upgrade_note
            candidate, changes = build(Note.parse(change.file.before or ""), typedef)
            return (
                bool(changes)
                and candidate.render() == change.file.after
                and not errors(validate(candidate.fields(), call.types()))
            )
        if not change.before:
            return bool(change.after.get("type_version", 1) == typedef.version)
        expected = compatible(change.before, typedef)
        return bool(expected.fields.get("type_version") == change.after.get("type_version"))
    except ValueError:
        return False
