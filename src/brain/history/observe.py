"""Noticing what the owner changed outside the engine.

The owner edits freely in Obsidian. `observe` compares every note with the engine's last
known version (`history.state`) and logs each difference as a change by ``owner:obsidian``,
with full before and after text, so the owner's own edits appear in history and can be undone.

* The first run records a **baseline** and logs nothing: before it, there is nothing to compare.
* A note that disappeared at one path and appeared at another with the same ID is one **move**
  (a rename in Obsidian), not a delete and a create.
* Observation writes only inside ``_brain/`` (the log and the state). It never changes a note.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from brain.core import fileio
from brain.core.catalog import DEFAULT_SKIP_DIRS, is_managed_instruction
from brain.core.ids import is_valid_id
from brain.core.lock import vault_lock
from brain.core.note import Note
from brain.core.types import Registry
from brain.history import state
from brain.history.changelog import Change, FileChange, record_observed

OWNER_OBSIDIAN = "owner:obsidian"


@dataclass
class ObserveResult:
    baseline: bool = False
    changes: list[Change] = field(default_factory=list)
    unknown_before: list[str] = field(default_factory=list)  # changed, but no earlier text kept


def note_paths(root: Path) -> list[str]:
    """Every note the engine tracks: Markdown files outside hidden and engine folders."""
    skip = {name.casefold() for name in DEFAULT_SKIP_DIRS}
    paths = []
    for path in root.rglob("*.md"):
        relative = path.relative_to(root)
        if any(part.startswith(".") or part.casefold() in skip for part in relative.parts[:-1]):
            continue
        if is_managed_instruction(path, relative):
            continue
        if not relative.name.startswith("."):
            paths.append(relative.as_posix())
    return sorted(paths)


def _note_id(text: str | None) -> str | None:
    if text is None:
        return None
    note = Note.parse(text)
    if note.frontmatter_error is not None:
        return None
    value = note.get("id")
    return value if is_valid_id(value) else None


def _indexed_files(root: Path) -> dict[str, tuple[int, int, str]] | None:
    """Read indexed size, mtime and digest without changing the index."""
    from brain.index.store import index_path

    path = index_path(root)
    if not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True)) as db:
            return {
                name: (size, mtime, sha)
                for name, size, mtime, sha in db.execute(
                    "SELECT path, size, mtime_ns, sha256 FROM files WHERE is_note = 1"
                )
            }
    except sqlite3.Error:
        return None


def _current_state(
    root: Path, *, index_current: bool = False
) -> tuple[dict[str, str], dict[str, str] | None]:
    """Use index hashes for unchanged notes; read text only when a file changed."""
    indexed = _indexed_files(root)
    if indexed is None:
        texts = {
            path: text
            for path in note_paths(root)
            if (text := fileio.read_text(root, path)) is not None
        }
        return {path: state.digest(text) for path, text in texts.items()}, texts

    if index_current:
        return {path: values[2] for path, values in indexed.items()}, None

    hashes: dict[str, str] = {}
    for relative in note_paths(root):
        path = fileio.vault_path(root, relative)
        try:
            stat = path.stat()
        except FileNotFoundError:
            continue
        previous = indexed.get(relative)
        if previous is not None and previous[:2] == (stat.st_size, stat.st_mtime_ns):
            hashes[relative] = previous[2]
        else:
            hashes[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes, None


def _refresh_index(root: Path, registry: Registry | None) -> bool:
    """Refresh a present index before observing, under the same reentrant vault lock."""
    from brain.index.store import ensure_refreshed, index_path

    if not index_path(root).is_file():
        return False
    if registry is None:
        from brain.interfaces.registry import load_registry

        registry = load_registry(root)
    ensure_refreshed(root, registry)
    return True


def pending_count(root: Path) -> int:
    """How many notes differ from the last known version, without recording anything."""
    known = state.load_known(root)
    if known is None:
        return 0
    from brain.index.store import refreshed_in_scope

    current, _ = _current_state(root, index_current=refreshed_in_scope(root))
    changed = sum(1 for path, sha in current.items() if known.get(path) != sha)
    return changed + sum(1 for path in known if path not in current)


def observe(
    root: Path, *, now: dt.datetime | None = None, registry: Registry | None = None
) -> ObserveResult:
    """Log every owner edit since the last observation, under the write lock."""
    with vault_lock(root, by=OWNER_OBSIDIAN):
        index_current = (
            _refresh_index(root, registry) if state.load_known(root) is not None else False
        )
        return _observe(root, now, index_current=index_current)


def _observe(root: Path, now: dt.datetime | None, *, index_current: bool = False) -> ObserveResult:
    known = state.load_known(root)
    today = (now or dt.datetime.now().astimezone()).date()
    if known is None:
        current: dict[str, str] = {}
        for path in note_paths(root):
            text = fileio.read_text(root, path)
            if text is not None:
                current[path] = text
        known = {path: state.store_blob(root, text) for path, text in current.items()}
        state.save_known(root, known)
        state.save_baseline(root, known, today)
        return ObserveResult(baseline=True)

    current_hashes, all_texts = _current_state(root, index_current=index_current)
    changed_paths = {path for path, sha in current_hashes.items() if known.get(path) != sha}
    current = (
        all_texts
        if all_texts is not None
        else {
            path: text
            for path in changed_paths
            if (text := fileio.read_text(root, path)) is not None
        }
    )
    result = ObserveResult()
    created: list[tuple[str, str]] = []
    removed: list[tuple[str, str]] = []
    for path, text in current.items():
        previous = known.get(path)
        if previous is None:
            created.append((path, text))
        elif path in changed_paths and previous != state.digest(text):
            before = state.read_blob(root, previous)
            if before is None:
                result.unknown_before.append(path)
                state.remember(root, [(path, text)])
                continue
            result.changes.append(
                record_observed(
                    root,
                    op="observed_edit",
                    by=OWNER_OBSIDIAN,
                    now=now,
                    note_id=_note_id(text),
                    files=[FileChange(path, before, text)],
                )
            )
    for path, sha in known.items():
        if path not in current_hashes:
            before = state.read_blob(root, sha)
            if before is None:
                result.unknown_before.append(path)
                state.remember(root, [(path, None)])
            else:
                removed.append((path, before))

    removed_by_id: dict[str, tuple[str, str]] = {}
    for path, text in removed:
        note_id = _note_id(text)
        if note_id is not None:
            removed_by_id.setdefault(note_id, (path, text))

    moved_from: set[str] = set()
    for path, text in created:
        note_id = _note_id(text)
        if note_id is not None and note_id in removed_by_id:
            old_path, old_text = removed_by_id.pop(note_id)
            moved_from.add(old_path)
            result.changes.append(
                record_observed(
                    root,
                    op="observed_move",
                    by=OWNER_OBSIDIAN,
                    now=now,
                    note_id=note_id,
                    files=[FileChange(old_path, old_text, None), FileChange(path, None, text)],
                    details={"from": old_path, "to": path},
                )
            )
        else:
            result.changes.append(
                record_observed(
                    root,
                    op="observed_create",
                    by=OWNER_OBSIDIAN,
                    now=now,
                    note_id=note_id,
                    files=[FileChange(path, None, text)],
                )
            )
    for path, text in removed:
        if path in moved_from:
            continue
        result.changes.append(
            record_observed(
                root,
                op="observed_delete",
                by=OWNER_OBSIDIAN,
                now=now,
                note_id=_note_id(text),
                files=[FileChange(path, text, None)],
            )
        )
    if not fileio.vault_path(root, state.BASELINE_FILE).exists():
        state.save_baseline(root, state.load_known(root) or {}, today)
    return result
