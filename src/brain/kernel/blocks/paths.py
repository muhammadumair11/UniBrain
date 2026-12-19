"""Vault files as plain paths: list every regular file, and fingerprint them by content.

Links are refused rather than followed, so a listing never leaves the folder it was asked about.
"""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path

from brain.kernel.blocks.digest import sha256_bytes


def plain_files(root: Path) -> list[Path]:
    """Every regular file under ``root``, sorted. Raises ValueError on any linked path inside."""
    entries = sorted(root.rglob("*"), key=lambda path: path.relative_to(root).parts)
    for entry in entries:
        if entry.is_symlink() or (hasattr(entry, "is_junction") and entry.is_junction()):
            raise ValueError("The vault contains a linked path. Move it aside before continuing.")
    return [item for item in entries if item.is_file()]


def file_hashes(
    root: Path, *, skip: Collection[str] = (), skip_prefixes: tuple[str, ...] = ()
) -> dict[str, str]:
    """Vault-relative POSIX path to SHA-256 of the bytes, for every plain file not skipped."""
    hashes = {}
    for path in plain_files(root):
        relative = path.relative_to(root).as_posix()
        if relative not in skip and not relative.startswith(skip_prefixes):
            hashes[relative] = sha256_bytes(path.read_bytes())
    return hashes
