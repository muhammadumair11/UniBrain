"""Ports: the engine's outside dependencies as small interfaces (D18).

Each port has one real adapter beside the code it wraps and an in-memory double in the tests;
one contract test suite (``tests/contracts``) runs against both, so a double can never drift
from the real thing. New code takes a port as an explicit argument, as commands take the
``Index`` handle: never looked up from a global.

| Port | Real adapter | What it hides |
|---|---|---|
| ``VaultStore`` | ``kernel.io.adapters.FsVault`` | exact, atomic, never-overwriting file IO |
| ``Lock`` | ``kernel.io.adapters.OsLock`` | the cross-process vault lock |
| ``SecretVault`` | ``secrets.adapter.VaultSecrets`` | the encrypted secret store |
| ``History`` | ``history.git_adapter.GitHistory`` | committing the vault with Git |
| ``VectorSource`` | ``meaning.vector_adapter.StoredVectors`` | the note vectors on disk |
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager
from typing import Any, BinaryIO, Protocol


class VaultStore(Protocol):
    """Files inside one vault, by vault-relative path (``/`` separators)."""

    def read_text(self, relative: str) -> str | None:
        """The exact text, or None when there is no such file."""

    def write_new(self, relative: str, text: str) -> None:
        """Create a file; FileExistsError if the name is taken (never overwrites)."""

    def replace(self, relative: str, text: str) -> None:
        """Replace a file's whole text at once."""

    def remove(self, relative: str) -> None:
        """Delete a file (FileNotFoundError if missing) and any folders it leaves empty."""

    def files(self) -> Iterator[str]:
        """Every file's relative path, sorted."""


class BinaryStore(Protocol):
    """Immutable byte objects and managed attachment publication."""

    def stage(self, stream: BinaryIO, limit: int) -> tuple[str, int]:
        """Retain a bounded stream; return its SHA-256 and exact size."""

    def verify(self, digest: str) -> int:
        """Verify an object's integrity and return its size."""

    def open(self, digest: str) -> AbstractContextManager[BinaryIO]:
        """Open a verified immutable object."""

    def publish(self, digest: str, relative: str) -> None:
        """Publish a new managed attachment without sharing mutable bytes."""


class Lock(Protocol):
    """One writer at a time per vault, across threads and processes."""

    def hold(self, *, by: str, timeout: float | None = None) -> AbstractContextManager[None]:
        """Hold the lock (re-entrant for the holder); LockBusyError after ``timeout``."""

    def holder(self) -> dict[str, Any] | None:
        """Who holds it, or None."""


class SecretVault(Protocol):
    """Secret values sealed with a key derived from the owner's master password."""

    def initialize(self, password: str) -> None:
        """Set the master password once; refused when empty or already set."""

    def authenticate(self, password: str) -> bytes:
        """The vault key for the right password; SecretStoreError otherwise."""

    def save(self, note_id: str, key: bytes, value: str, *, rotate: bool = False) -> None:
        """Store a value; replacing one needs ``rotate``."""

    def read(self, note_id: str, key: bytes) -> str:
        """The stored value; SecretStoreError when missing or the key is wrong."""


class History(Protocol):
    """Batching the vault's changes into Git commits."""

    def commit(self, *, by: str, reason: str | None = None, init: bool = False) -> Any:
        """Commit every change since the last commit (a ``CommitResult``)."""

    def messages(self) -> list[str]:
        """Commit messages, newest first; empty without a repository."""


class VectorSource(Protocol):
    """Note vectors, one or more sections per note, for meaning search."""

    def vectors(self, only: set[str]) -> dict[str, list[list[float]]]:
        """The vectors of the notes in ``only`` that have any, in stable order."""
