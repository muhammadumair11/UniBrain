"""SHA-256 digests of bytes, text and JSON values.

Some digests are stored (proposals, operations, change state), so a JSON digest must keep the
exact ``json.dumps`` options its caller has always used. Pass them explicitly.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any, BinaryIO


def sha256_bytes(data: bytes) -> str:
    """Hex SHA-256 of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    """Hex SHA-256 of text encoded as UTF-8."""
    return sha256_bytes(text.encode("utf-8"))


def sha256_json(
    value: Any,
    *,
    sort_keys: bool = False,
    ensure_ascii: bool = True,
    default: Callable[[Any], Any] | None = None,
) -> str:
    """Hex SHA-256 of ``json.dumps(value, ...)`` with the given options, encoded as UTF-8."""
    text = json.dumps(value, sort_keys=sort_keys, ensure_ascii=ensure_ascii, default=default)
    return sha256_text(text)


def sha256_stream(
    stream: BinaryIO, output: BinaryIO | None = None, *, limit: int | None = None
) -> tuple[str, int]:
    """Hash a bounded stream and optionally copy it without buffering the whole file."""
    digest = hashlib.sha256()
    size = 0
    while chunk := stream.read(1024 * 1024):
        size += len(chunk)
        if limit is not None and size > limit:
            raise ValueError("The file exceeds the import size limit.")
        digest.update(chunk)
        if output is not None:
            output.write(chunk)
    return digest.hexdigest(), size
