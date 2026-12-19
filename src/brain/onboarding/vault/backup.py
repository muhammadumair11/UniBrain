"""Encrypted vault backups: make one, restore one, and where they go by default."""

import base64
import datetime as dt
import io
import json
import secrets
import shutil
import tempfile
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

from cryptography.exceptions import InvalidTag

from brain.kernel.blocks.paths import plain_files
from brain.secrets import binary
from brain.secrets.store import SecretStoreError, _derive, _open

BACKUP_AAD = b"brain/vault-backup/v1"
STREAM_HEADER = b"UNIBRAIN-BACKUP-2\n"
STREAM_AAD = b"unibrain/vault-backup/v2\x00"


def backup(root: Path, path: Path, password: str) -> None:
    if not password or path.resolve().is_relative_to(root.resolve()) or path.exists():
        raise ValueError("Choose a new backup file outside the vault and a nonempty password.")
    salt = secrets.token_bytes(16)
    key = _derive(password, salt)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryFile() as buffer:
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
            for source in plain_files(root):
                relative = source.relative_to(root).as_posix()
                if relative.startswith(("_brain/assets/staging/", "_brain/assets/delivery/")):
                    continue
                archive.write(source, relative)
        buffer.seek(0)
        output = path.open("xb")
        try:
            with output:
                output.write(STREAM_HEADER + salt)
                binary.seal(buffer, output, key, aad=STREAM_AAD + salt)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
    try:
        with _backup_archive(path, password) as archive:
            if archive.testzip() is not None:
                raise ValueError("The encrypted backup failed verification.")
    except Exception:
        path.unlink()
        raise


@contextmanager
def _backup_archive(path: Path, password: str) -> Iterator[zipfile.ZipFile]:
    """Read version 2 with bounded memory, retaining legacy version 1 compatibility."""
    with path.open("rb") as source, tempfile.TemporaryFile() as restored:
        if source.read(len(STREAM_HEADER)) != STREAM_HEADER:
            with _legacy_archive(path, password) as archive:
                yield archive
            return
        try:
            salt = source.read(16)
            if len(salt) != 16:
                raise ValueError("invalid backup salt")
            # Binary decryption accepts a stream starting at its own frame.
            with tempfile.TemporaryFile() as frame:
                shutil.copyfileobj(source, frame, 1024 * 1024)
                frame.seek(0)
                binary.unseal(
                    frame, restored, _derive(password, salt), aad=STREAM_AAD + salt, limit=1024**4
                )
            restored.seek(0)
            archive = zipfile.ZipFile(restored)
        except (ValueError, InvalidTag, zipfile.BadZipFile) as exc:
            raise SecretStoreError("The backup could not be opened with that password.") from exc
        with archive:
            yield archive


def _legacy_archive(path: Path, password: str) -> zipfile.ZipFile:
    try:
        packet = json.loads(path.read_text(encoding="utf-8"))
        salt = base64.b64decode(packet["salt"], validate=True)
        if packet["version"] != 1 or len(salt) != 16:
            raise ValueError("invalid backup format")
        key = _derive(password, salt)
        return zipfile.ZipFile(io.BytesIO(_open(key, packet, BACKUP_AAD)))
    except (KeyError, TypeError, ValueError, InvalidTag, zipfile.BadZipFile) as exc:
        raise SecretStoreError("The backup could not be opened with that password.") from exc


def restore_backup(path: Path, target: Path, password: str) -> None:
    if target.exists():
        raise ValueError("Choose a new destination for the restored vault.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with (
        _backup_archive(path, password) as archive,
        tempfile.TemporaryDirectory(prefix=".brain-restore-", dir=target.parent) as work,
    ):
        stage = Path(work) / "restored"
        stage.mkdir()
        for info in archive.infolist():
            name = PurePosixPath(info.filename)
            if (
                name.is_absolute()
                or not name.parts
                or any(
                    part in {"..", "."} or ":" in part or "\\" in part or part.rstrip(" .") != part
                    for part in name.parts
                )
                or info.is_dir()
            ):
                raise ValueError("The backup contains an invalid entry path.")
            file = stage / name
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("xb") as handle, archive.open(info) as entry:
                shutil.copyfileobj(entry, handle)
        if target.exists():
            raise FileExistsError(target)
        stage.rename(target)


def default_backup(root: Path) -> Path:
    return root.parent / f"{root.name}-{dt.datetime.now():%Y%m%d-%H%M%S}.brain-backup"
