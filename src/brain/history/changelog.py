"""The change log: every write, who made it, and how to undo it.

Each change is one line of JSON appended to ``_brain/changelog/YYYY-MM.jsonl``. Lines are
never edited or removed. A change records every file it touched with the file's full text
before and after, so undo can restore it **byte for byte**, including renames that rewrote links
in many notes. A short human summary (which field, old and new value) sits alongside for
`history`.

Applying a change is optimistic: each file must still contain exactly what the operation read.
If the owner edited the note in Obsidian in the meantime, the change is refused with a
conflict instead of overwriting their edit. Files are written first, then the log line; if a
file write fails half-way, the files already written are put back.

Why full texts rather than diffs: undo must be exact and simple to trust. Notes are small, so
the log stays small; content-addressed storage can replace inline text later without changing
the format of a change.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from brain.core import fileio
from brain.core.ids import new_id
from brain.core.lock import vault_lock
from brain.history import state

LOG_FOLDER = "_brain/changelog"
LOG_VERSION = 1


class ConflictError(RuntimeError):
    """A file no longer contains what the change expected; nothing was changed."""


@dataclass(frozen=True)
class FileChange:
    path: str
    before: str | None  # None: the file did not exist
    after: str | None  # None: the file is removed


@dataclass(frozen=True)
class Change:
    id: str
    at: str
    by: str
    op: str
    note_id: str | None
    files: tuple[FileChange, ...]
    details: dict[str, Any] = field(default_factory=dict)
    policy: str = "apply"
    undoes: str | None = None
    version: int = LOG_VERSION

    @property
    def paths(self) -> set[str]:
        return {f.path for f in self.files}


def _change_id(now: dt.datetime) -> str:
    return "c_" + new_id(timestamp_ms=int(now.timestamp() * 1000))


def _log_file(root: Path, at: dt.datetime) -> Path:
    return fileio.vault_path(root, f"{LOG_FOLDER}/{at:%Y-%m}.jsonl")


def apply_changes(
    root: Path,
    *,
    op: str,
    by: str,
    files: Sequence[FileChange],
    note_id: str | None = None,
    details: dict[str, Any] | None = None,
    now: dt.datetime | None = None,
    undoes: str | None = None,
    policy: str = "apply",
) -> Change:
    """Check, write and log one change. Raises ConflictError if a file changed meanwhile.

    `policy` records how the change got here: "apply" (allowed at once), "review" (approved by
    the owner from the review queue) or "observed" (an edit the owner made outside the engine).
    """
    moment = (now or dt.datetime.now()).astimezone()
    from brain.agency import consent

    if consent.allowed(by):
        accepted = consent.CURRENT.get()
        assert accepted is not None
        details = {
            **(details or {}),
            "approval_channel": "chat-client-attested",
            "chat_action": accepted["target"],
            "confirmation": accepted["confirmation"],
        }
    with vault_lock(root, by=by):  # check, write and log as one step
        for item in files:
            current = fileio.read_text(root, item.path)
            if current != item.before:
                what = "doesn't exist" if current is None else "was changed"
                raise ConflictError(
                    f"{item.path} {what} since it was read; nothing was changed. "
                    "Read it again and retry"
                )

        done: list[FileChange] = []
        try:
            for item in _order(files):
                _write(root, item)
                done.append(item)
        except Exception:
            for item in reversed(done):
                _write(root, FileChange(item.path, item.after, item.before))
            raise

        change = Change(
            id=_change_id(moment),
            at=moment.isoformat(timespec="seconds"),
            by=by,
            op=op,
            note_id=note_id,
            files=tuple(files),
            details=details or {},
            policy=policy,
            undoes=undoes,
        )
        _append(root, change, moment)
        state.remember(root, [(item.path, item.after) for item in files])
        return change


def _order(files: Sequence[FileChange]) -> list[FileChange]:
    """Remove before create, so a move between names that differ only in case works."""
    return sorted(files, key=lambda item: 0 if item.after is None else 1)


def _write(root: Path, item: FileChange) -> None:
    if item.after is None:
        if item.before is not None:
            fileio.remove(root, item.path)
    elif item.before is None:
        fileio.write_new(root, item.path, item.after)
    else:
        fileio.replace(root, item.path, item.after)


def _append(root: Path, change: Change, moment: dt.datetime) -> None:
    path = _log_file(root, moment)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(asdict(change), ensure_ascii=False, sort_keys=True) + "\n"
    with path.open("a", encoding="utf-8", newline="") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())


# ---------------------------------------------------------------------------------- reading


def _from_json(data: dict[str, Any]) -> Change:
    files = tuple(FileChange(**item) for item in data.pop("files"))
    return Change(files=files, **data)


def read_log(root: Path) -> Iterator[Change]:
    """Every change, oldest first."""
    folder = fileio.vault_path(root, LOG_FOLDER)
    if not folder.is_dir():
        return
    for path in sorted(folder.glob("*.jsonl")):
        with path.open(encoding="utf-8", newline="") as handle:
            for line in handle:
                if line.strip():
                    yield _from_json(json.loads(line))


def find_change(root: Path, change_id: str) -> Change | None:
    return next((c for c in read_log(root) if c.id == change_id), None)


def history(root: Path, *, note_id: str | None = None, path: str | None = None) -> list[Change]:
    """Changes to one note, oldest first, following it across renames."""
    if note_id is None and path is None:
        return list(read_log(root))
    paths = {path.casefold()} if path else set()
    found = []
    for change in read_log(root):
        touched = {p.casefold() for p in change.paths}
        if (note_id is not None and change.note_id == note_id) or (paths & touched):
            found.append(change)
            if change.op == "rename":
                paths |= touched
    return found


def undo(root: Path, change_id: str, *, by: str, now: dt.datetime | None = None) -> Change:
    """Reverse one change exactly. Undo is itself a change, so it can be undone too.

    Refused with ConflictError if any file has changed since: undo later changes first, or edit
    by hand.
    """
    original = find_change(root, change_id)
    if original is None:
        raise KeyError(f"no change with id {change_id}")
    reverse = [FileChange(item.path, item.after, item.before) for item in original.files]
    return apply_changes(
        root,
        op="undo",
        by=by,
        files=reverse,
        note_id=original.note_id,
        details={"undid_op": original.op},
        now=now,
        undoes=original.id,
    )


def record_observed(
    root: Path,
    *,
    op: str,
    by: str,
    files: Sequence[FileChange],
    note_id: str | None = None,
    details: dict[str, Any] | None = None,
    now: dt.datetime | None = None,
) -> Change:
    """Log a change that already happened outside the engine (an owner edit in Obsidian).

    Nothing is written to the notes. The change has full before and after texts, so it can be
    undone like any other.
    """
    moment = (now or dt.datetime.now()).astimezone()
    change = Change(
        id=_change_id(moment),
        at=moment.isoformat(timespec="seconds"),
        by=by,
        op=op,
        note_id=note_id,
        files=tuple(files),
        details=details or {},
        policy="observed",
    )
    with vault_lock(root, by=by):
        _append(root, change, moment)
        state.remember(root, [(item.path, item.after) for item in files])
    return change
