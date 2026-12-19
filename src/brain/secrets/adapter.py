"""The encrypted secret store behind the ``SecretVault`` port (``kernel/ports.py``)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from brain.secrets import store


@dataclass(frozen=True)
class VaultSecrets:
    root: Path

    def initialize(self, password: str) -> None:
        store.initialize(self.root, password)

    def authenticate(self, password: str) -> bytes:
        return store.authenticate(self.root, password)

    def save(self, note_id: str, key: bytes, value: str, *, rotate: bool = False) -> None:
        store.save(self.root, note_id, key, value, rotate=rotate)

    def read(self, note_id: str, key: bytes) -> str:
        return store.decrypt_value(note_id, store.encrypted_value(self.root, note_id), key)
