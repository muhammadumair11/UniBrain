"""Immutable binary storage and history never touch a real vault."""

import io
import json

import pytest

from brain.history.changelog import ConflictError, FileChange, apply_changes, undo
from brain.kernel.blocks.digest import sha256_bytes
from brain.kernel.io.binary import FsBinaryStore, reference


def test_binary_bytes_round_trip_and_visible_edits_do_not_change_recovery(tmp_path):
    store = FsBinaryStore(tmp_path)
    data = b"\x00\xff\xfe\x80PDF\r\n" * 2000
    digest, size = store.stage(io.BytesIO(data), len(data))
    assert digest == sha256_bytes(data)
    assert size == len(data)
    target = "Attachments/Documents/example/original.pdf"
    store.publish(digest, target)
    assert (tmp_path / target).read_bytes() == data
    (tmp_path / target).write_bytes(b"owner edit")
    with store.open(digest) as stream:
        assert stream.read() == data
    with pytest.raises(FileExistsError):
        store.publish(digest, target)


def test_oversized_or_broken_stream_leaves_no_object_or_staging_file(tmp_path):
    store = FsBinaryStore(tmp_path)
    with pytest.raises(ValueError, match="limit"):
        store.stage(io.BytesIO(b"too large"), 2)
    assert not list((tmp_path / "_brain/assets/staging").iterdir())
    assert not (tmp_path / "_brain/assets/objects").exists()


def test_binary_history_is_small_and_undo_detects_owner_changes(tmp_path):
    data = b"\x00\xff" * 100000
    store = FsBinaryStore(tmp_path)
    digest, _ = store.stage(io.BytesIO(data), len(data))
    target = "Attachments/Documents/example/original.pdf"
    change = apply_changes(
        tmp_path,
        op="create",
        by="ai:test",
        consent=None,
        files=[FileChange(target, None, reference(digest))],
    )
    log = next((tmp_path / "_brain/changelog").glob("*.jsonl"))
    packet = json.loads(log.read_text())
    assert len(log.read_bytes()) < 2000
    assert packet["files"][0]["after"] == reference(digest)
    assert (tmp_path / target).read_bytes() == data
    reverted = undo(tmp_path, change.id, by="ai:test", consent=None)
    assert not (tmp_path / target).exists()
    undo(tmp_path, reverted.id, by="ai:test", consent=None)
    assert (tmp_path / target).read_bytes() == data
    (tmp_path / target).write_bytes(b"manual change")
    with pytest.raises(ConflictError):
        undo(tmp_path, change.id, by="ai:test", consent=None)
    assert (tmp_path / target).read_bytes() == b"manual change"


@pytest.mark.parametrize(
    "relative",
    [
        "../escape.pdf",
        "Attachments/Documents/../escape.pdf",
        "Attachments/Documents/a/b:stream",
        "Attachments/Documents/a/../b",
        "Attachments/Documents/a/CON.",
        "_brain/assets/private",
        "Attachments\\Documents\\a",
    ],
)
def test_binary_publication_rejects_unsafe_destinations(tmp_path, relative):
    store = FsBinaryStore(tmp_path)
    digest, _ = store.stage(io.BytesIO(b"test"), 4)
    with pytest.raises(ValueError):
        store.publish(digest, relative)


def test_corrupt_recovery_object_cannot_be_published(tmp_path):
    store = FsBinaryStore(tmp_path)
    digest, _ = store.stage(io.BytesIO(b"test"), 4)
    store.object_path(digest).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="integrity"):
        store.publish(digest, "Attachments/Documents/a/file.pdf")
    assert not (tmp_path / "Attachments/Documents/a/file.pdf").exists()
