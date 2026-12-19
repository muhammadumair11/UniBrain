"""Archive reconstruction refuses corrupt, ambiguous and over-expanded payloads."""

import base64
import io
import zlib

import pytest

from brain.kernel.blocks.digest import sha256_bytes
from brain.read import document_archive


@pytest.mark.parametrize("damage", ["hash", "truncated", "appended", "encoding"])
def test_bad_archive_never_becomes_a_native_original(damage):
    content = b"verified historical bytes"
    compressed = zlib.compress(content)
    expected = {"digest": sha256_bytes(content), "size": len(content)}
    if damage == "hash":
        expected["digest"] = "0" * 64
    if damage == "truncated":
        compressed = compressed[:-3]
    if damage == "appended":
        compressed += b"appended data"
    encoded = base64.b64encode(compressed).decode()
    if damage == "encoding":
        encoded += "!"
    with pytest.raises(ValueError):
        document_archive.decode([encoded], io.BytesIO(), expected)


def test_archive_expansion_limit_is_enforced_incrementally(monkeypatch):
    monkeypatch.setattr(document_archive, "LIMIT", 128)
    content = b"0" * 1000
    encoded = base64.b64encode(zlib.compress(content)).decode()
    with pytest.raises(ValueError, match="size limit"):
        document_archive.decode(
            [encoded], io.BytesIO(), {"digest": sha256_bytes(content), "size": len(content)}
        )


def test_multipart_order_is_required():
    text = (
        "- UB: document.pdf\nSHA-256: " + "0" * 64 + "\nOriginal bytes: 1\n"
        "Original bytes are stored in 2 numbered payload records.\n"
        "[[Archive payload 002]]\n[[Archive payload 001]]"
    )
    with pytest.raises(ValueError, match="order"):
        document_archive.describe("archive", text)
