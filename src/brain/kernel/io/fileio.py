"""Reading and writing vault files exactly and safely.

* Text is read and written as UTF-8 with newlines untouched, so a file's bytes only change when
  an operation means to change them.
* New files are created without ever overwriting: a temporary file in the same folder, flushed
  to disk, then hard-linked into place, which fails if the name is taken.
* Existing files are replaced atomically (temporary file, then rename over the original), so a
  crash leaves either the old or the new version, never half of each.
"""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path, PurePosixPath


def vault_path(root: Path, relative: str) -> Path:
    """The file at ``relative`` inside the vault. Refuses any path that leads outside it
    (``..``, an absolute path, a drive, or a Windows backslash path), whatever the caller."""
    target = root / PurePosixPath(relative)
    base = os.path.normpath(root)
    if os.path.commonpath([base, os.path.normpath(target)]) != base:
        raise ValueError(f"{relative} is outside the vault")
    return target


def read_text(root: Path, relative: str) -> str | None:
    """The file's exact text, or None if it doesn't exist."""
    path = vault_path(root, relative)
    if not path.is_file():
        return None
    with path.open(encoding="utf-8", newline="") as handle:
        return handle.read()


def _temp_beside(target: Path, text: str) -> str:
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=target.parent, prefix=".brain-", suffix=".tmp")
    with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
        stream.write(text)
        stream.flush()
        os.fsync(stream.fileno())
    return temp_name


def write_new(root: Path, relative: str, text: str) -> None:
    """Create a file; raise FileExistsError if anything already has that name."""
    target = vault_path(root, relative)
    temp_name = _temp_beside(target, text)
    try:
        try:
            os.link(temp_name, target)
        except (OSError, NotImplementedError) as exc:
            if target.exists():
                raise FileExistsError(f"{relative} already exists; not overwritten") from exc
            os.replace(temp_name, target)  # file systems without hard links
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def replace_atomic(source: str, target: Path) -> None:
    """A short Windows sharing violation may outlive a reader. Never unlink the target."""
    for delay in (0.01, 0.025, 0.05, 0.1, 0.2):
        try:
            os.replace(source, target)
            return
        except PermissionError as exc:
            if os.name != "nt" or getattr(exc, "winerror", None) not in {5, 32, 33}:
                raise
            time.sleep(delay)
    os.replace(source, target)


def replace(root: Path, relative: str, text: str) -> None:
    """Replace an existing file's content atomically."""
    target = vault_path(root, relative)
    temp_name = _temp_beside(target, text)
    try:
        replace_atomic(temp_name, target)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def remove(root: Path, relative: str) -> None:
    vault_path(root, relative).unlink()
    _prune_empty_folders(root, vault_path(root, relative).parent)


def _prune_empty_folders(root: Path, folder: Path) -> None:
    """Remove folders left empty by a move or an undo, up to (not including) the vault root."""
    root = root.resolve()
    current = folder.resolve()
    while current != root and root in current.parents:
        try:
            current.rmdir()
        except OSError:
            return
        current = current.parent
