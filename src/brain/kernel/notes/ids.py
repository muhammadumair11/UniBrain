"""Stable note IDs.

A note's ID lives in its frontmatter (`id:`) and never changes, even when the note is renamed
or moved, so links and history survive reorganisation. IDs are ULIDs: 26 characters of
Crockford base32 (no I, L, O or U), the first 10 encoding the creation time in milliseconds
and the last 16 random. They sort by creation time and are safe in file names and URLs.
"""

from __future__ import annotations

import datetime as dt
import re
import secrets
import time

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_DECODE = {char: index for index, char in enumerate(_ALPHABET)}
_ID_PATTERN = re.compile(r"^[0-7][0-9A-HJKMNP-TV-Z]{25}$")
_MAX_TIME_MS = (1 << 48) - 1


def _encode(value: int, length: int) -> str:
    chars = []
    for _ in range(length):
        value, index = divmod(value, 32)
        chars.append(_ALPHABET[index])
    return "".join(reversed(chars))


def new_id(*, timestamp_ms: int | None = None, randomness: bytes | None = None) -> str:
    """A new ULID. Both arguments exist for deterministic tests; normal callers pass neither."""
    ms = int(time.time() * 1000) if timestamp_ms is None else timestamp_ms
    if not 0 <= ms <= _MAX_TIME_MS:
        raise ValueError("timestamp out of ULID range")
    rand = secrets.token_bytes(10) if randomness is None else randomness
    if len(rand) != 10:
        raise ValueError("randomness must be exactly 10 bytes")
    return _encode(ms, 10) + _encode(int.from_bytes(rand, "big"), 16)


def is_valid_id(value: object) -> bool:
    return isinstance(value, str) and bool(_ID_PATTERN.match(value))


def id_created_at(value: str) -> dt.datetime:
    """The creation time encoded in an ID (UTC)."""
    if not is_valid_id(value):
        raise ValueError(f"not a valid ID: {value!r}")
    ms = 0
    for char in value[:10]:
        ms = ms * 32 + _DECODE[char]
    return dt.datetime.fromtimestamp(ms / 1000, tz=dt.UTC)
