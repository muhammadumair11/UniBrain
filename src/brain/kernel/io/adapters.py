"""Filesystem adapters for the ``VaultStore`` and ``Lock`` ports (``kernel/ports.py``)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from brain.kernel.io import fileio, lock


@dataclass(frozen=True)
class FsVault:
    root: Path

    def read_text(self, relative: str) -> str | None:
        return fileio.read_text(self.root, relative)

    def write_new(self, relative: str, text: str) -> None:
        fileio.write_new(self.root, relative, text)

    def replace(self, relative: str, text: str) -> None:
        fileio.replace(self.root, relative, text)

    def remove(self, relative: str) -> None:
        fileio.remove(self.root, relative)

    def files(self) -> Iterator[str]:
        found = (p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file())
        yield from sorted(found)


@dataclass(frozen=True)
class OsLock:
    root: Path

    def hold(self, *, by: str, timeout: float | None = None) -> AbstractContextManager[None]:
        return lock.vault_lock(self.root, by=by, timeout=timeout)

    def holder(self) -> dict[str, Any] | None:
        return lock.holder(self.root)
