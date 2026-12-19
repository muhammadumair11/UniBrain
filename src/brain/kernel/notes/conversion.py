"""Explicit field conversions. Only a reviewed proposal may publish this result."""

import re
from typing import Any

from brain.kernel.notes.note import Note
from brain.kernel.notes.version import stamp
from brain.kernel.types import UNIVERSAL_FIELDS, MigrationStep, TypeDef
from brain.kernel.types.migrate import _apply_step, migrate

PROTECTED = set(UNIVERSAL_FIELDS) | {
    "type",
    "type_version",
    "status",
    "encrypted",
    "asset",
    "source",
    "body",
    "sections",
    "sensitivity",
    "use_limits",
    "id",
    "title",
    "created",
    "updated",
}


def _guard(step: MigrationStep, fields: dict[str, Any]) -> None:
    touched = set(step.rename) | set(step.rename.values()) | set(step.set_default)
    touched.update(step.drop)
    touched.update(step.map_values)
    if not all(isinstance(k, str) and k for k in touched):
        raise ValueError("All migration fields must have text names.")
    if touched & PROTECTED:
        raise ValueError("A conversion cannot rewrite identity, access or engine fields.")
    if set(step.drop) & (set(fields) | set(step.rename.values())):
        raise ValueError("This step would discard a stored field. Preserve it before converting.")
    if set(step.set_default) & set(step.rename.values()):
        raise ValueError("Apply defaults and renames in separate steps.")
    if any(key in fields and fields[key] is None for key in step.set_default):
        raise ValueError("An explicit empty value cannot be replaced with an inferred default.")
    if len(set(step.rename.values())) != len(step.rename) or set(step.rename) & set(
        step.rename.values()
    ):
        raise ValueError("Resolve overlapping renames in separate version steps.")


def _rename(note: Note, old: str, new: str) -> Note:
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]*", new):
        raise ValueError("Review the new key's YAML spelling.")
    front, count = re.subn(
        rf"(?m)^{re.escape(old)}(?=[ \t]*:)", lambda _: new, note.frontmatter_text
    )
    if count != 1:
        raise ValueError("The original key cannot be renamed without reformatting YAML.")
    return Note.parse(note.bom + note.opening + front + note.closing + note.body)


def _step(note: Note, step: MigrationStep) -> Note:
    fields = note.fields()
    _guard(step, fields)
    _apply_step(fields, [], step)
    for old, new in step.rename.items():
        if old in note.fields():
            note = _rename(note, old, new)
    for key in sorted(set(step.set_default) | set(step.map_values)):
        if key in fields and note.get(key) != fields[key]:
            note.set(key, fields[key])
    if fields != note.fields():
        raise ValueError("The converted fields did not round-trip.")
    return note


def convert_note(note: Note, typedef: TypeDef) -> tuple[Note, list[str]]:
    """Rebuild a candidate from the original bytes and the installed chain."""
    original = note.render()
    working = Note.parse(original)
    try:
        target = migrate(note.fields(), typedef)
        if not target.changed:
            return working, []
        if not working.can_edit_lines():
            raise ValueError("Review inline YAML before migrating it.")
        for step in typedef.migrations:
            if step.from_version >= target.from_version:
                working = _step(working, step)
        working, changes = stamp(working, target)
    except (TypeError, KeyError, IndexError) as exc:
        raise ValueError("A migration value has an unsupported shape.") from exc
    if working.body != note.body or working.bom != note.bom:
        raise ValueError("Conversion would change the Markdown body.")
    if re.findall(r"#[^\r\n]*", working.frontmatter_text) != re.findall(
        r"#[^\r\n]*", note.frontmatter_text
    ):
        raise ValueError("Conversion would change a YAML comment. Review the note first.")
    return working, changes
