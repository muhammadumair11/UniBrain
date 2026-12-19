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
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from brain.history import state
from brain.history.changelog import Change, FileChange, record_observed
from brain.index.store import Index
from brain.kernel.blocks.digest import sha256_bytes
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.kernel.notes.catalog import DEFAULT_SKIP_DIRS, is_managed_instruction
from brain.kernel.notes.ids import is_valid_id
from brain.kernel.notes.note import Note
from brain.kernel.types import Registry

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
            hashes[relative] = sha256_bytes(path.read_bytes())
    return hashes, None


def _refresh_index(index: Index, registry: Registry | None) -> bool:
    """Refresh a present index before observing, under the same reentrant vault lock."""
    from brain.index.store import index_path

    root = index.root
    if not index_path(root).is_file():
        return False
    if registry is None:
        from brain.kernel.types.resolve import load_registry

        registry = load_registry(root)
    index.ensure_fresh(registry)
    return True


def pending_count(root: Path, *, index_fresh: bool) -> int:
    """How many notes differ from the last known version, without recording anything.

    ``index_fresh`` says whether this command already refreshed the index; only then are the
    index's file hashes trusted instead of hashing every note again.
    """
    known = state.load_known(root)
    if known is None:
        return 0
    current, _ = _current_state(root, index_current=index_fresh)
    changed = sum(1 for path, sha in current.items() if known.get(path) != sha)
    return changed + sum(1 for path in known if path not in current)


def observe(
    index: Index, *, now: dt.datetime | None = None, registry: Registry | None = None
) -> ObserveResult:
    """Log every owner edit since the last observation, under the write lock."""
    root = index.root
    with vault_lock(root, by=OWNER_OBSIDIAN):
        index_current = (
            _refresh_index(index, registry) if state.load_known(root) is not None else False
        )
        return _observe(root, now, index_current=index_current)


def _observe(root: Path, now: dt.datetime | None, *, index_current: bool = False) -> ObserveResult:
    known = state.load_known(root)
    today = (now or dt.datetime.now().astimezone()).date()
    if known is None:
        return _baseline(root, today)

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
    created = _record_edits(root, now, known, current, changed_paths, result)
    removed = _removed(root, known, current_hashes, result)
    moved_from = _record_moves_and_creates(root, now, created, removed, result)
    _record_deletes(root, now, removed, moved_from, result)
    if not fileio.vault_path(root, state.BASELINE_FILE).exists():
        state.save_baseline(root, state.load_known(root) or {}, today)
    return result


def _baseline(root: Path, today: dt.date) -> ObserveResult:
    """The first run: remember every note as it is now and log nothing."""
    current: dict[str, str] = {}
    for path in note_paths(root):
        text = fileio.read_text(root, path)
        if text is not None:
            current[path] = text
    known = {path: state.store_blob(root, text) for path, text in current.items()}
    state.save_known(root, known)
    state.save_baseline(root, known, today)
    return ObserveResult(baseline=True)


def _record_edits(
    root: Path,
    now: dt.datetime | None,
    known: dict[str, str],
    current: dict[str, str],
    changed_paths: set[str],
    result: ObserveResult,
) -> list[tuple[str, str]]:
    """Log each edited note; return the notes that are new at their path."""
    created: list[tuple[str, str]] = []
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
    return created


def _removed(
    root: Path, known: dict[str, str], current_hashes: dict[str, str], result: ObserveResult
) -> list[tuple[str, str]]:
    """The notes gone from their known path, with their last known text."""
    removed: list[tuple[str, str]] = []
    for path, sha in known.items():
        if path not in current_hashes:
            before = state.read_blob(root, sha)
            if before is None:
                result.unknown_before.append(path)
                state.remember(root, [(path, None)])
            else:
                removed.append((path, before))
    return removed


def _record_moves_and_creates(
    root: Path,
    now: dt.datetime | None,
    created: list[tuple[str, str]],
    removed: list[tuple[str, str]],
    result: ObserveResult,
) -> set[str]:
    """Log a new note as a move when a removed note had its ID, otherwise as a create.

    Returns the paths the moved notes left.
    """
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
    return moved_from


def _record_deletes(
    root: Path,
    now: dt.datetime | None,
    removed: list[tuple[str, str]],
    moved_from: set[str],
    result: ObserveResult,
) -> None:
    """Log every removed note that was not moved."""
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
