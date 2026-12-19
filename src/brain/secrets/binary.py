"""Streaming authenticated encryption for binary originals and bounded-memory backups."""

from __future__ import annotations

import secrets
from typing import Protocol

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

MAGIC = b"UNIBRAIN-BINARY-1\n"
CHUNK = 1024 * 1024


class Input(Protocol):
    def read(self, size: int = -1, /) -> bytes: ...
    def seek(self, offset: int, whence: int = 0, /) -> int: ...
    def tell(self) -> int: ...


class Output(Protocol):
    def write(self, data: bytes, /) -> int: ...


def seal(source: Input, target: Output, key: bytes, *, aad: bytes) -> None:
    """Encrypt a stream with authenticated framing, without buffering its entire contents."""
    nonce = secrets.token_bytes(12)
    encryptor = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    encryptor.authenticate_additional_data(MAGIC + aad)
    target.write(MAGIC + nonce)
    while chunk := source.read(CHUNK):
        target.write(encryptor.update(chunk))
    target.write(encryptor.finalize())
    target.write(encryptor.tag)


def unseal(source: Input, target: Output, key: bytes, *, aad: bytes, limit: int) -> None:
    """Decrypt into private staging; callers publish plaintext only after authentication."""
    if source.read(len(MAGIC)) != MAGIC:
        raise ValueError("The encrypted binary frame is invalid.")
    nonce = source.read(12)
    start = source.tell()
    source.seek(0, 2)
    end = source.tell() - 16
    if len(nonce) != 12 or end < start or end - start > limit:
        raise ValueError("The encrypted binary is truncated or exceeds its size limit.")
    source.seek(end)
    tag = source.read(16)
    decryptor = Cipher(algorithms.AES(key), modes.GCM(nonce, tag)).decryptor()
    decryptor.authenticate_additional_data(MAGIC + aad)
    source.seek(start)
    remaining = end - start
    while remaining:
        chunk = source.read(min(CHUNK, remaining))
        if not chunk:
            raise ValueError("The encrypted binary is truncated.")
        target.write(decryptor.update(chunk))
        remaining -= len(chunk)
    target.write(decryptor.finalize())
