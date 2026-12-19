"""I-2: undo restores every touched file byte for byte.
I-3: an edit made outside the engine between reading and writing is a conflict, never an
overwrite."""

import tempfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from strategies import PATHS, TEXT

from brain.history.changelog import ConflictError, FileChange, apply_changes, read_log, undo
from brain.kernel.io import fileio

# A change: write this text to this path (None deletes it).
CHANGES = st.lists(st.tuples(PATHS, st.one_of(st.none(), TEXT)), min_size=1, max_size=12)


def _files(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and "_brain" not in p.relative_to(root).parts
    }


@given(st.dictionaries(PATHS, TEXT, max_size=3), CHANGES)
def test_undoing_every_change_restores_the_vault(start: dict[str, str], changes) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for path, text in start.items():
            fileio.write_new(root, path, text)
        before = _files(root)
        done = []
        for path, after in changes:
            current = fileio.read_text(root, path)
            if current == after:
                continue
            change = apply_changes(
                root, op="test", by="owner", files=[FileChange(path, current, after)], consent=None
            )
            done.append(change.id)
        for change_id in reversed(done):
            undo(root, change_id, by="owner", consent=None)
        assert _files(root) == before


@given(TEXT, TEXT)
def test_undo_of_an_undo_restores_the_change(old: str, new: str) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        fileio.write_new(root, "n.md", old)
        if old == new:
            return
        change = apply_changes(
            root, op="t", by="owner", files=[FileChange("n.md", old, new)], consent=None
        )
        back = undo(root, change.id, by="owner", consent=None)
        assert fileio.read_text(root, "n.md") == old
        undo(root, back.id, by="owner", consent=None)
        assert fileio.read_text(root, "n.md") == new


@given(TEXT, TEXT, TEXT)
def test_an_outside_edit_is_never_overwritten(old: str, owner: str, ai: str) -> None:
    if owner == old:
        return
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        fileio.write_new(root, "n.md", old)
        planned = FileChange("n.md", fileio.read_text(root, "n.md"), ai)
        (root / "n.md").write_bytes(owner.encode())  # the owner edits in Obsidian meanwhile
        logged = len(list(read_log(root)))
        with pytest.raises(ConflictError):
            apply_changes(root, op="t", by="ai:test", files=[planned], consent=None)
        assert (root / "n.md").read_bytes() == owner.encode()
        assert len(list(read_log(root))) == logged


@given(TEXT, TEXT)
def test_a_file_created_meanwhile_is_never_overwritten(owner: str, ai: str) -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "n.md").write_bytes(owner.encode())
        with pytest.raises(ConflictError):
            apply_changes(
                root, op="t", by="ai:test", files=[FileChange("n.md", None, ai)], consent=None
            )
        assert (root / "n.md").read_bytes() == owner.encode()
