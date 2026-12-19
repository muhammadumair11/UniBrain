"""Real and memory binary stores retain exact immutable bytes and never overwrite."""

import io

import pytest
from support.binary_store import MemoryBinaryStore

from brain.kernel.io.binary import FsBinaryStore


@pytest.fixture(params=["filesystem", "memory"])
def store(request, tmp_path):
    return FsBinaryStore(tmp_path) if request.param == "filesystem" else MemoryBinaryStore()


def test_binary_store_exact_stream_duplicate_and_no_overwrite(store):
    content = bytes(range(256)) * 5000
    digest, size = store.stage(io.BytesIO(content), len(content))
    assert size == len(content)
    assert store.stage(io.BytesIO(content), len(content)) == (digest, size)
    with store.open(digest) as stream:
        assert stream.read() == content
    target = "Attachments/Documents/example/original.pdf"
    store.publish(digest, target)
    with pytest.raises(FileExistsError):
        store.publish(digest, target)


def test_oversized_stream_does_not_publish_a_recovery_object(store):
    with pytest.raises(ValueError):
        store.stage(io.BytesIO(b"over-limit"), 2)
    digest, size = store.stage(io.BytesIO(b""), 2)
    assert size == 0
    assert store.verify(digest) == 0
