"""Owner-run repairs that `check` suggests (`unibrain check --fix ids`).

`check` itself never changes anything. A repair is a separate, explicit command the owner
runs; it is logged as one change, so the whole repair can be undone in one step.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path

from brain.agency import consent
from brain.core import fileio
from brain.core.catalog import Catalog
from brain.core.ids import is_valid_id, new_id
from brain.core.note import Note
from brain.core.types import Registry
from brain.history.changelog import Change, FileChange, apply_changes
from brain.secrets.notes import is_encrypted
from brain.write.queue import OWNER, ReviewError


@dataclass
class FixResult:
    fixed: list[str] = field(default_factory=list)
    change: Change | None = None


def fix_ids(
    root: Path, registry: Registry, *, by: str, now: dt.datetime | None = None
) -> FixResult:
    """Give every typed note without an ID a new one (owner only)."""
    if by != OWNER and not consent.allowed(by):
        raise ReviewError("only the owner runs repairs")
    moment = now or dt.datetime.now()
    catalog = Catalog.scan(root)
    used = {entry.id for entry in catalog.notes() if entry.id}
    files: list[FileChange] = []
    result = FixResult()
    for index, entry in enumerate(catalog.notes()):
        if entry.id is not None or entry.type not in registry:
            continue
        text = fileio.read_text(root, entry.path)
        if text is None:
            continue
        note = Note.parse(text)
        if is_encrypted(note) or note.frontmatter_error is not None or is_valid_id(note.get("id")):
            continue
        note_id = new_id(timestamp_ms=int(moment.timestamp() * 1000) + index)
        while note_id in used:
            note_id = new_id(timestamp_ms=int(moment.timestamp() * 1000) + index)
        used.add(note_id)
        if note.get("id") is not None:
            note.delete("id")
        note.set("id", note_id, first=True)
        files.append(FileChange(entry.path, text, note.render()))
        result.fixed.append(entry.path)
    if files:
        result.change = apply_changes(
            root, op="fix_ids", by=by, files=files, now=moment, details={"notes": len(files)}
        )
    return result
