"""Bounded, content-addressed binary objects and safe attachment publication."""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

from brain.kernel.blocks.digest import sha256_stream
from brain.kernel.io import fileio

PREFIX = "unibrain-blob-v1:"
CHUNK = 1024 * 1024
DEFAULT_LIMIT = 100 * CHUNK


def reference(digest: str) -> str:
    """Return a versioned immutable-object reference, validating its digest."""
    if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        raise ValueError("Invalid binary object digest.")
    return PREFIX + digest


def blob_digest(value: str | None) -> str | None:
    """Read a binary reference; ordinary text is never treated as a reference."""
    if value is None or not value.startswith(PREFIX):
        return None
    digest = value.removeprefix(PREFIX)
    reference(digest)
    return digest


def safe_target(root: Path, relative: str) -> Path:
    """Refuse destinations escaping the managed attachment namespace."""
    root = root.absolute()
    parts = relative.split("/")
    if (
        not relative.startswith("Attachments/Documents/")
        or any(part in {"", ".", ".."} or ":" in part or "\\" in part for part in parts)
        or any(part.rstrip(" .") != part for part in parts)
        or any(
            re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?", part) for part in parts
        )
    ):
        raise ValueError("Binary changes require a safe managed attachment path.")
    target = fileio.vault_path(root, relative)
    check = target
    while check != root:
        if check.is_symlink() or check.is_junction():
            raise ValueError("Linked attachment destinations are refused.")
        check = check.parent
    check = root
    for part in parts:
        if check.is_dir() and any(
            p.name.casefold() == part.casefold() and p.name != part for p in check.iterdir()
        ):
            raise ValueError("Case-only attachment path collisions are refused.")
        check = check / part
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError("The attachment destination escapes the vault.")
    return target


class FsBinaryStore:
    """Immutable recovery objects, with bounded-memory streaming file operations."""

    def __init__(self, root: Path):
        self.root = root.absolute()

    def object_path(self, digest: str) -> Path:
        """Resolve a verified digest inside the engine's immutable object store."""
        reference(digest)
        relative = f"_brain/assets/objects/{digest[:2]}/{digest}"
        target = fileio.vault_path(self.root, relative)
        check = target
        while check != self.root:
            if check.is_symlink() or check.is_junction():
                raise ValueError("Linked binary storage is refused.")
            check = check.parent
        return target

    def stage(self, stream: BinaryIO, limit: int = DEFAULT_LIMIT) -> tuple[str, int]:
        """Store exact bytes once; oversized or interrupted streams publish nothing."""
        folder = self.root / "_brain/assets/staging"
        for parent in [folder, *folder.parents]:
            if parent == self.root:
                break
            if parent.is_symlink() or parent.is_junction():
                raise ValueError("Linked binary staging is refused.")
        folder.mkdir(parents=True, exist_ok=True)
        if not folder.resolve().is_relative_to(self.root.resolve()):
            raise ValueError("Staging escapes the vault.")
        descriptor, name = tempfile.mkstemp(prefix="asset-", dir=folder)
        try:
            with os.fdopen(descriptor, "wb") as output:
                digest, size = sha256_stream(stream, output, limit=limit)
                output.flush()
                os.fsync(output.fileno())
            target = self.object_path(digest)
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                if self.verify(digest) != size:
                    raise ValueError("The existing binary object is corrupt.")
            else:
                os.replace(name, target)
            return digest, size
        finally:
            with contextlib.suppress(FileNotFoundError):
                Path(name).unlink()

    def verify(self, digest: str) -> int:
        """Verify an immutable object's bytes and return its size."""
        with self.object_path(digest).open("rb") as stream:
            found, size = sha256_stream(stream)
        if found != digest:
            raise ValueError("Binary object failed its integrity check.")
        return size

    @contextlib.contextmanager
    def open(self, digest: str) -> Iterator[BinaryIO]:
        """Open an integrity-checked object for bounded reads."""
        self.verify(digest)
        with self.object_path(digest).open("rb") as stream:
            yield stream

    def publish(self, digest: str, relative: str) -> None:
        """Copy an immutable object to a new visible file, never hard-linking it."""
        self._materialize(digest, relative, replace=False)

    def replace(self, digest: str, relative: str) -> None:
        """Atomically restore an existing attachment after its conflict check."""
        self._materialize(digest, relative, replace=True)

    def _materialize(self, digest: str, relative: str, *, replace: bool) -> None:
        target = safe_target(self.root, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(prefix=".brain-", dir=target.parent)
        try:
            with os.fdopen(descriptor, "wb") as output, self.open(digest) as source:
                shutil.copyfileobj(source, output, CHUNK)
                output.flush()
                os.fsync(output.fileno())
            # The caller holds the vault lock; do not overwrite owner edits.
            if replace:
                os.replace(name, target)
            elif os.name == "nt":
                # Windows rename refuses an existing destination even without hard-link support.
                os.rename(name, target)
            else:
                # Link only the fresh copy, never the immutable object. Atomic no-overwrite.
                os.link(name, target)
        finally:
            with contextlib.suppress(FileNotFoundError):
                Path(name).unlink()


def current_reference(root: Path, relative: str) -> str | None:
    """Hash a current attachment for optimistic transaction conflict checks."""
    path = safe_target(root, relative)
    if not path.exists():
        return None
    with path.open("rb") as stream:
        digest, _ = sha256_stream(stream)
    return reference(digest)
