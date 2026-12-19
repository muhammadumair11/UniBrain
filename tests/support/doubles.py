"""In-memory doubles of the ports in ``brain.kernel.ports``. ``tests/contracts`` runs the same
contract against each double and its real adapter, so they cannot drift apart."""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from brain.history.changelog import read_log
from brain.history.gitbatch import CommitResult
from brain.kernel.io.lock import LockBusyError
from brain.secrets.store import SecretStoreError


def _inside(relative: str) -> str:
    path = PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts or "\\" in relative:
        raise ValueError(f"{relative} is outside the vault")
    return str(path)


@dataclass
class MemoryVault:
    data: dict[str, str] = field(default_factory=dict)

    def read_text(self, relative: str) -> str | None:
        return self.data.get(_inside(relative))

    def write_new(self, relative: str, text: str) -> None:
        if _inside(relative) in self.data:
            raise FileExistsError(f"{relative} already exists; not overwritten")
        self.data[_inside(relative)] = text

    def replace(self, relative: str, text: str) -> None:
        self.data[_inside(relative)] = text

    def remove(self, relative: str) -> None:
        if _inside(relative) not in self.data:
            raise FileNotFoundError(relative)
        del self.data[_inside(relative)]

    def files(self) -> Iterator[str]:
        yield from sorted(self.data)


@dataclass
class MemoryLock:
    _lock: threading.RLock = field(default_factory=threading.RLock)
    _holder: dict[str, Any] | None = None
    _depth: int = 0

    @contextmanager
    def hold(self, *, by: str, timeout: float | None = None) -> Iterator[None]:
        if not self._lock.acquire(timeout=-1 if timeout is None else timeout):
            raise LockBusyError(f"the vault is busy ({self._holder})", self._holder)
        try:
            self._depth += 1
            self._holder = self._holder or {"by": by}
            yield
        finally:
            self._depth -= 1
            if not self._depth:
                self._holder = None
            self._lock.release()

    def holder(self) -> dict[str, Any] | None:
        return self._holder


@dataclass
class MemorySecrets:
    _verifier: bytes | None = None
    _values: dict[str, tuple[bytes, str]] = field(default_factory=dict)

    @staticmethod
    def _key(password: str) -> bytes:
        return hashlib.sha256(b"double:" + password.encode()).digest()

    def initialize(self, password: str) -> None:
        if not password:
            raise SecretStoreError("Choose a nonempty master password.")
        if self._verifier is not None:
            raise SecretStoreError("The master password is already set.")
        self._verifier = self._key(password)

    def authenticate(self, password: str) -> bytes:
        if self._verifier is None or self._key(password) != self._verifier:
            raise SecretStoreError("The master password is not correct.")
        return self._verifier

    def save(self, note_id: str, key: bytes, value: str, *, rotate: bool = False) -> None:
        if not value:
            raise SecretStoreError("Enter a nonempty secret value.")
        if note_id in self._values and not rotate:
            raise SecretStoreError("This secret already has a value; rotate it instead.")
        self._values[note_id] = (key, value)

    def read(self, note_id: str, key: bytes) -> str:
        if note_id not in self._values:
            raise SecretStoreError("This secret has no stored value.")
        stored_key, value = self._values[note_id]
        if stored_key != key:
            raise SecretStoreError("The stored value could not be authenticated.")
        return value


@dataclass
class MemoryHistory:
    """Commits counted against the vault's own change log, as Git batches them."""

    root: Path
    _commits: list[str] = field(default_factory=list)
    _seen: int = 0
    _repository: bool = False

    def commit(self, *, by: str, reason: str | None = None, init: bool = False) -> CommitResult:
        if not self._repository and not init:
            return CommitResult("no-repository", reason="no repository", fix="commit --init")
        self._repository = True
        changes = len(list(read_log(self.root)))
        if changes == self._seen:
            return CommitResult("nothing-to-commit")
        message = reason or f"{changes - self._seen} changes"
        self._commits.insert(0, message)
        count, self._seen = changes - self._seen, changes
        return CommitResult("committed", commit=f"memory-{len(self._commits)}", changes=count)

    def messages(self) -> list[str]:
        return list(self._commits)


@dataclass
class MemoryVectors:
    data: dict[str, list[list[float]]] = field(default_factory=dict)

    def vectors(self, only: set[str]) -> dict[str, list[list[float]]]:
        return {path: self.data[path] for path in sorted(self.data) if path in only}
