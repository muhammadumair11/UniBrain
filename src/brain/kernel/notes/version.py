"""Lossless migration of a single parsed record in memory."""

import re

from brain.kernel.notes.note import Note
from brain.kernel.types import TypeDef
from brain.kernel.types.migrate import MigrationResult, compatible


def upgrade_note(note: Note, typedef: TypeDef) -> tuple[Note, list[str]]:
    """Change only the version scalar, preserving even inline YAML comments."""
    upgrade = compatible(note.fields(), typedef)
    if not upgrade.changed:
        return note, []
    return stamp(note, upgrade)


def stamp(note: Note, upgrade: MigrationResult) -> tuple[Note, list[str]]:
    if "type_version" in note.fields():
        front, count = re.subn(
            rf"(?m)^(type_version[ \t]*:[ \t]*){upgrade.from_version}(?=[ \t]*(?:#.*)?\r?$)",
            lambda match: match[1] + str(upgrade.to_version),
            note.frontmatter_text,
        )
        if count != 1:
            raise ValueError("Review the formatting of type_version before upgrading.")
        note = Note.parse(note.bom + note.opening + front + note.closing + note.body)
    else:
        front = note.frontmatter_text + f"type_version: {upgrade.to_version}{note.newline}"
        note = Note.parse(note.bom + note.opening + front + note.closing + note.body)
    if note.fields() != upgrade.fields:
        raise ValueError("Version update changed other properties.")
    return note, upgrade.changes
