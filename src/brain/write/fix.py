"""Owner-run repairs that `check` suggests (`unibrain check --fix ids`).

`check` itself never changes anything. A repair is a separate, explicit command the owner
runs; it is logged as one change, so the whole repair can be undone in one step.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path

from brain.history.changelog import Change, FileChange, apply_changes
from brain.kernel.context import Consent
from brain.kernel.io import fileio
from brain.kernel.notes.catalog import Catalog
from brain.kernel.notes.conversion import convert_note
from brain.kernel.notes.ids import is_valid_id, new_id
from brain.kernel.notes.note import Note
from brain.kernel.notes.version import upgrade_note
from brain.kernel.types import Registry
from brain.kernel.validation import errors, validate
from brain.secrets.notes import is_encrypted
from brain.write.queue import OWNER, ReviewError


@dataclass
class FixResult:
    fixed: list[str] = field(default_factory=list)
    change: Change | None = None


def fix_ids(
    root: Path,
    registry: Registry,
    *,
    by: str,
    consent: Consent | None,
    now: dt.datetime | None = None,
) -> FixResult:
    """Give every typed note without an ID a new one (owner only)."""
    if by != OWNER and (consent is None or consent.actor != by):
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
            root,
            op="fix_ids",
            by=by,
            files=files,
            now=moment,
            details={"notes": len(files)},
            consent=consent,
        )
    return result


@dataclass
class VersionBatch:
    files: list[FileChange] = field(default_factory=list)
    changes: dict[str, list[str]] = field(default_factory=dict)
    issues: dict[str, str] = field(default_factory=dict)
    blocked: int = 0
    remaining: int = 0


def version_batch(root: Path, registry: Registry, name: str, *, convert: bool) -> VersionBatch:
    """No private record paths or contents enter the proposal or the report."""
    batch = VersionBatch()
    typedef = registry[name]
    build = convert_note if convert else upgrade_note
    for entry in sorted(Catalog.scan(root).notes(), key=lambda e: e.path):
        if entry.type != name or name == "secret":
            continue
        text = fileio.read_text(root, entry.path)
        if not text:
            continue
        note = Note.parse(text)
        if (
            note.frontmatter_error
            or is_encrypted(note)
            or note.get("use_limits")
            or note.get("type") != name
            or note.get("sensitivity", typedef.sensitivity_default.value)
            not in ("personal", "public")
        ):
            continue
        try:
            upgraded, changes = build(note, typedef)
            if changes and errors(validate(upgraded.fields(), registry)):
                raise ValueError("Repair validation errors before migrating this record.")
        except ValueError as exc:
            batch.blocked += 1
            if len(batch.issues) < 25:
                batch.issues[entry.path] = str(exc)
            continue
        if changes and len(batch.files) < 25:
            batch.files.append(FileChange(entry.path, text, upgraded.render()))
            batch.changes[entry.path] = changes
        elif changes:
            batch.remaining += 1
    return batch
