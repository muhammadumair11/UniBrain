"""Recognize inert legacy archive records and decode bounded verified originals."""

from __future__ import annotations

import base64
import re
import zlib
from collections.abc import Iterable
from typing import Any, BinaryIO

from brain.kernel.blocks.digest import sha256_stream, sha256_text

LIMIT = 100 * 1024 * 1024
FRAME = re.compile(r"```base64-zlib\s*\n([A-Za-z0-9+/=\r\n]+)\n```", re.MULTILINE)


def describe(ref: str, text: str) -> dict[str, Any]:
    """Accept the explicitly recognized migration format, not arbitrary prose instructions."""
    digest = re.search(r"^SHA-256: ([0-9a-f]{64})$", text, re.MULTILINE)
    size = re.search(r"^Original bytes: (\d+)$", text, re.MULTILINE)
    locator = re.search(r"^- (?:UB|DP): (.+)$", text, re.MULTILINE)
    if not digest or not size or not locator or int(size[1]) > LIMIT:
        raise ValueError("The source is not a recognized bounded original-file archive.")
    name = locator[1].replace("\\", "/").rsplit("/", 1)[-1]
    if not name or name in {".", ".."}:
        raise ValueError("The archive has no usable original filename.")
    parts = re.search(r"Original bytes are stored in (\d+) numbered payload records", text)
    chunks = re.findall(r"\[\[([^\]\n]+ payload \d{3})\]\]", text)
    if parts:
        if len(chunks) != int(parts[1]) or len(set(chunks)) != len(chunks):
            raise ValueError("The archive payload parts are missing or duplicated.")
        if any(not chunk.endswith(f"payload {i:03}") for i, chunk in enumerate(chunks, 1)):
            raise ValueError("The archive payload parts are out of order.")
    elif len(FRAME.findall(text)) != 1:
        raise ValueError("The archive has no single recognized payload frame.")
    return {
        "ref": ref,
        "source_digest": sha256_text(text),
        "digest": digest[1],
        "size": int(size[1]),
        "filename": name,
        "chunks": chunks,
    }


def payload(text: str) -> str:
    frames = FRAME.findall(text)
    if len(frames) != 1:
        raise ValueError("A payload record must contain exactly one inert archive frame.")
    return "".join(frames[0].split())


def decode(parts: Iterable[str], target: BinaryIO, expected: dict[str, Any]) -> None:
    """Decode incrementally, refusing oversized, truncated, appended or corrupt data."""
    inflater = zlib.decompressobj()
    count = 0
    carry = ""
    encoded = 0
    for part in parts:
        encoded += len(part)
        if encoded > 2 * LIMIT:
            raise ValueError("The compressed archive exceeds its input limit.")
        carry += part
        while len(carry) >= 65536:
            count = _expand(inflater, base64.b64decode(carry[:65536], validate=True), target, count)
            carry = carry[65536:]
    if carry:
        count = _expand(inflater, base64.b64decode(carry, validate=True), target, count)
    if not inflater.eof or inflater.unused_data or inflater.unconsumed_tail:
        raise ValueError("The compressed archive is incomplete or has appended data.")
    target.seek(0)
    digest, size = sha256_stream(target, limit=LIMIT)
    if digest != expected["digest"] or size != expected["size"]:
        raise ValueError("The recovered original does not match its recorded hash and size.")


def _expand(inflater: Any, data: bytes, target: BinaryIO, count: int) -> int:
    output = inflater.decompress(data, LIMIT - count + 1)
    count += len(output)
    if count > LIMIT:
        raise ValueError("The decompressed archive exceeds the original-file size limit.")
    target.write(output)
    return count
