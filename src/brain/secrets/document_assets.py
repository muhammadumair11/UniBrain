"""Authenticated private originals and short-lived, grant-bound local delivery."""

from __future__ import annotations

import os
import shutil
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from cryptography.exceptions import InvalidTag

from brain.kernel.assets import Asset, scratch_prefix
from brain.kernel.blocks.digest import sha256_stream
from brain.secrets import binary
from brain.secrets.session_access import ConfidentialGrant


def cleanup_expired(root: Path) -> None:
    """Retry expiry cleanup after a crashed client, without following linked files."""
    for path in Path(tempfile.gettempdir()).glob(scratch_prefix(root, "private-delivery") + "*"):
        try:
            if not path.is_symlink() and time.time() - path.stat().st_mtime > 600:
                path.unlink()
        except OSError:
            pass
    temporary = Path(tempfile.gettempdir()).resolve()
    for kind in ("private-import", "extract", "archive"):
        prefix = scratch_prefix(root, kind)
        for path in temporary.glob(prefix + "*"):
            try:
                if (
                    path.is_dir()
                    and not path.is_symlink()
                    and not path.is_junction()
                    and path.resolve().parent == temporary
                    and time.time() - path.stat().st_mtime > 600
                ):
                    shutil.rmtree(path)
            except OSError:
                pass


def aad(asset: Asset) -> bytes:
    return b"unibrain/document/v1\x00" + str(asset.plaintext_digest or asset.digest).encode("ascii")


@contextmanager
def encrypted_source(
    source: Path, asset: Asset, key: bytes, limit: int, root: Path
) -> Iterator[tuple[Path, Asset]]:
    """Snapshot, check and encrypt a supplied original before it enters vault history."""
    with tempfile.TemporaryDirectory(prefix=scratch_prefix(root, "private-import")) as work:
        folder = Path(work)
        snapshot = folder / "original"
        with source.open("rb") as stream, snapshot.open("xb") as output:
            digest, size = sha256_stream(stream, output, limit=limit)
        if (digest, size) != (asset.digest, asset.size):
            raise ValueError("The source changed during import; inspect it and retry.")
        target = folder / "encrypted"
        with snapshot.open("rb") as stream, target.open("xb") as output:
            binary.seal(stream, output, key, aad=aad(asset))
        snapshot.unlink()
        with target.open("rb") as stream:
            cipher_digest, cipher_size = sha256_stream(stream)
        protected = asset.model_copy(
            update={
                "digest": cipher_digest,
                "size": cipher_size,
                "encrypted": True,
                "plaintext_digest": digest,
                "plaintext_size": size,
            }
        )
        yield target, protected


def deliver(
    path: Path, asset: Asset, grant: ConfidentialGrant, purpose: str | None, root: Path
) -> Path:
    """Release authenticated bytes only while the same purpose-bound grant is active."""
    active = grant.active(purpose)
    if active is None or not asset.encrypted:
        raise ValueError("Private delivery requires an active confidential grant.")
    descriptor, name = tempfile.mkstemp(
        prefix=scratch_prefix(root, "private-delivery"), suffix=Path(asset.filename).suffix
    )
    target = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as output, path.open("rb") as stream:
            binary.unseal(stream, output, active[1], aad=aad(asset), limit=100 * 1024 * 1024)
        with target.open("rb") as stream:
            digest, size = sha256_stream(stream)
        if (digest, size) != (asset.plaintext_digest, asset.plaintext_size):
            raise ValueError("The confidential original failed its integrity check.")
        if not grant.retain(target, purpose, active[0]):
            raise ValueError("Confidential access expired during delivery.")
        return target
    except InvalidTag:
        target.unlink(missing_ok=True)
        raise ValueError("The confidential original could not be authenticated.") from None
    except BaseException:
        target.unlink(missing_ok=True)
        raise
