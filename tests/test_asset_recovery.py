"""Interrupted asset transactions settle without overwriting manual changes."""

import io
from dataclasses import asdict

import pytest

from brain.history import asset_journal, binary, changelog
from brain.history.changelog import Change, FileChange, apply_changes
from brain.kernel.io.binary import FsBinaryStore, reference


def prepared(root):
    store = FsBinaryStore(root)
    digest, _ = store.stage(io.BytesIO(b"\x00original\xff"), 100)
    files = (
        FileChange("Attachments/Documents/a/original.pdf", None, reference(digest)),
        FileChange("07 Sources/Documents/Example.md", None, "---\ntype: document\n---\n"),
    )
    change = Change("c_recovery", "2026-01-01T00:00:00+00:00", "ai:test", "create", None, files)
    journal = asset_journal.begin(root, asdict(change), "_brain/changelog/2026-01.jsonl")
    return change, journal


def test_crash_before_commit_rolls_back_both_file_kinds(tmp_path):
    change, _ = prepared(tmp_path)
    for item in change.files:
        asset_journal.restore_file(tmp_path, asdict(item), item.after)
    with pytest.raises(changelog.ConflictError, match="interrupted"):
        apply_changes(tmp_path, op="create", by="ai:test", consent=None, files=[])
    result = asset_journal.recover(tmp_path, by="ai:test")
    assert result[0]["status"] == "rolled-back"
    assert all(not (tmp_path / item.path).exists() for item in change.files)
    assert not asset_journal.pending(tmp_path)


def test_crash_after_commit_preserves_document_and_original(tmp_path):
    import datetime as dt

    change, _ = prepared(tmp_path)
    for item in change.files:
        asset_journal.restore_file(tmp_path, asdict(item), item.after)
    changelog._append(tmp_path, change, dt.datetime(2026, 1, 1, tzinfo=dt.UTC))
    result = asset_journal.recover(tmp_path, by="ai:test")
    assert result[0]["status"] == "completed"
    for item in change.files:
        assert binary.current(tmp_path, item.path, item.before, item.after) == item.after


def test_recovery_refuses_an_owner_edit(tmp_path):
    change, journal = prepared(tmp_path)
    item = change.files[0]
    asset_journal.restore_file(tmp_path, asdict(item), item.after)
    (tmp_path / item.path).write_bytes(b"manual revision")
    with pytest.raises(ValueError, match="owner"):
        asset_journal.recover(tmp_path, by="ai:test")
    assert (tmp_path / item.path).read_bytes() == b"manual revision"
    assert (tmp_path / journal).exists()


def test_failed_history_append_rolls_back_visible_files(tmp_path, monkeypatch):
    change, journal = prepared(tmp_path)
    asset_journal.finish(tmp_path, journal)

    def fail(*args):
        raise OSError("simulated disk full")

    monkeypatch.setattr(changelog, "_append", fail)
    with pytest.raises(OSError, match="disk full"):
        apply_changes(tmp_path, op="create", by="ai:test", files=change.files, consent=None)
    assert all(not (tmp_path / item.path).exists() for item in change.files)
    assert not asset_journal.pending(tmp_path)
