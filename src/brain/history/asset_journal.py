"""Crash recovery for native assets, record migrations and undo."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from brain.history import binary, state
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock

FOLDER = "_brain/assets/transactions"


def pending(root: Path) -> bool:
    """Whether a prior transaction must settle before another write."""
    return any((root / FOLDER).glob("*.json"))


def _history_hash(path: Path, size: int) -> str:
    """Check the existing log prefix without buffering a potentially large history."""
    digest = hashlib.sha256()
    if size:
        with path.open("rb") as stream:
            while size:
                chunk = stream.read(min(size, 1024 * 1024))
                if not chunk:
                    raise ValueError("History is shorter than the saved transaction offset.")
                size -= len(chunk)
                digest.update(chunk)
    return digest.hexdigest()


def begin(root: Path, change: dict[str, Any], log: str) -> str | None:
    """Durably record a protected transaction before its first visible file changes."""
    details = change.get("details") or {}
    protected = details.get("migration") or change.get("op") == "undo"
    if not protected and not any(
        binary.is_binary(f["before"], f["after"]) for f in change["files"]
    ):
        return None
    target = fileio.vault_path(root, log)
    relative = f"{FOLDER}/{change['id']}.json"
    offset = target.stat().st_size if target.exists() else 0
    packet = {
        "version": 2,
        "history_hash": _history_hash(target, offset),
        "change": change,
        "log": log,
        "offset": offset,
    }
    fileio.write_new(root, relative, json.dumps(packet, ensure_ascii=False))
    return relative


def receipted(root: Path, relative: str) -> bool:
    """A complete log entry is the commit point even if a later step raised."""
    packet = json.loads(fileio.read_text(root, relative) or "{}")
    return _committed(fileio.vault_path(root, packet["log"]), packet)


def finish(root: Path, relative: str | None) -> None:
    """Remove a journal only after file publication, history and observation succeeded."""
    if relative:
        fileio.remove(root, relative)


def restore_file(root: Path, item: dict[str, Any], value: str | None) -> None:
    """Restore one journaled file without interpreting binary bytes as text."""
    if binary.is_binary(item["before"], item["after"]):
        binary.write(root, item["path"], item["after"], value)
    elif value is None:
        if fileio.read_text(root, item["path"]) is not None:
            fileio.remove(root, item["path"])
    elif fileio.read_text(root, item["path"]) is None:
        fileio.write_new(root, item["path"], value)
    else:
        fileio.replace(root, item["path"], value)


def rollback_log(root: Path, relative: str | None) -> None:
    """Discard an uncommitted partial log append while the writer lock is held."""
    if relative:
        packet = json.loads(fileio.read_text(root, relative) or "{}")
        log = fileio.vault_path(root, packet["log"])
        if log.exists():
            with log.open("r+b") as stream:
                stream.truncate(packet["offset"])
                stream.flush()
                os.fsync(stream.fileno())


def recover(
    root: Path, *, by: str, reconcile: Callable[[str], None] | None = None
) -> list[dict[str, str]]:
    """Finish committed transactions or roll back incomplete ones without losing owner edits."""
    results = []
    with vault_lock(root, by=by):
        for journal in sorted((root / FOLDER).glob("*.json")):
            packet = json.loads(journal.read_text(encoding="utf-8"))
            change = packet["change"]
            log = fileio.vault_path(root, packet["log"])
            committed = _committed(log, packet)
            for item in change["files"]:
                current = binary.current(root, item["path"], item["before"], item["after"])
                if current not in (item["before"], item["after"]):
                    raise ValueError(
                        "A recovery target changed; preserve the owner's edit and review recovery."
                    )
            if committed:
                for item in change["files"]:
                    restore_file(root, item, item["after"])
                status = "completed"
            else:
                rollback_log(root, journal.relative_to(root).as_posix())
                for item in reversed(change["files"]):
                    restore_file(root, item, item["before"])
                status = "rolled-back"
            values = [
                (f["path"], f["after"] if committed else f["before"])
                for f in change["files"]
                if not binary.is_binary(f["before"], f["after"])
            ]
            state.remember(root, values)
            if committed and reconcile and change.get("details", {}).get("proposal"):
                reconcile(change["id"])
            journal.unlink()
            results.append({"change_id": change["id"], "status": status})
    return results


def _committed(log: Path, packet: dict[str, Any]) -> bool:
    """Accept only the exact journaled receipt, or a partial append of that receipt."""
    offset, change = packet["offset"], packet["change"]
    size = log.stat().st_size if log.exists() else 0
    if offset < 0 or size < offset:
        raise ValueError("History is missing or shortened. Restore it before recovery.")
    if packet.get("version") not in (1, 2):
        raise ValueError("Unknown recovery journal version. Keep the journal for review.")
    if packet["version"] == 2 and packet.get("history_hash") != _history_hash(log, offset):
        raise ValueError("Existing history changed. Preserve it and the journal for review.")
    if size == offset:
        return False
    with log.open("rb") as stream:
        stream.seek(offset)
        tail = stream.read()
    expected = (json.dumps(change, ensure_ascii=False, sort_keys=True) + "\n").encode()
    if tail == expected:
        return True
    if expected.startswith(tail):
        return False
    raise ValueError("History changed during recovery. Preserve it for review.")
