"""One writer at a time: the vault write lock.

Every operation that changes the vault (applying a change, logging an observed edit, making or
deciding a proposal, observing, committing to git) runs while holding this lock. Together with
the optimistic check in the change log ("the file still holds what was read"), two writers can
never interleave: the first one applies, and the second either applies on top (a different
note) or gets a clear conflict (the same note). Nothing is half-written and no log line is lost.

How it works:

* The lock is an **operating-system lock** on ``_brain/lock`` (``flock`` on macOS and Linux,
  ``msvcrt.locking`` on Windows). The operating system releases it when the holding process
  ends, even after a crash, so a stale lock can't block the vault and no time-based takeover is
  needed (the old vault tool needed a 5-minute rule because its lock was a plain file).
* Inside one process the lock is **reentrant**: approving a proposal holds it and then applies
  the change, which takes it again. Threads in the same process wait for each other.
* A writer that can't get the lock within ``timeout`` seconds gets a ``LockBusyError`` naming
  who holds it (``by``, process and machine), so the message is something a person or an AI can
  act on: wait and retry.
* The lock file stays in place between uses (deleting it would race with the next writer); it
  holds the current holder's details while the lock is taken and is empty otherwise. ``check``
  never takes the lock: it only reads.

Network shares: locks over SMB are unreliable, and the engine is meant to run where the
files are. If the file system refuses locking, ``LockUnsupportedError`` explains that.
"""

from __future__ import annotations

import datetime as dt
import errno
import json
import os
import socket
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from brain.kernel.errors import BrainError
from brain.kernel.io import fileio

LOCK_FILE = "_brain/lock"
DEFAULT_TIMEOUT = 10.0  # seconds; engine writes take milliseconds, so this is generous
_POLL = 0.02
_WINDOWS_OFFSET = 0x7FFFFFF0  # Windows locks a byte range; lock one byte far past the details


class LockBusyError(BrainError, RuntimeError):
    """Another writer holds the vault lock and didn't release it in time. Nothing was changed."""

    code = "busy"
    fix = "Wait for the current write and retry."

    def __init__(self, message: str, holder: dict[str, Any] | None) -> None:
        super().__init__(message)
        self.holder = holder


class LockUnsupportedError(OSError):
    """The file system can't lock files (typically a network share)."""


@dataclass
class _Held:
    """This process's hold on one vault's lock."""

    rlock: threading.RLock
    depth: int = 0
    fd: int | None = None


_registry: dict[str, _Held] = {}
_registry_guard = threading.Lock()


def _key(root: Path) -> str:
    return os.path.normcase(str(root.resolve()))


def _entry(root: Path) -> _Held:
    with _registry_guard:
        return _registry.setdefault(_key(root), _Held(rlock=threading.RLock()))


# ----------------------------------------------------------------------- operating-system lock

_UNSUPPORTED = {errno.ENOLCK, errno.EOPNOTSUPP, getattr(errno, "ENOTSUP", errno.EOPNOTSUPP)}


def _try_os_lock(fd: int) -> bool:
    """Take the OS lock without waiting. True if taken, False if someone else holds it."""
    try:
        if sys.platform == "win32":
            import msvcrt

            os.lseek(fd, _WINDOWS_OFFSET, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        if exc.errno in _UNSUPPORTED:
            raise LockUnsupportedError(
                exc.errno,
                "this folder's file system can't lock files (is the vault on a network share?). "
                "Run the engine on the machine that holds the vault",
            ) from exc
        return False
    return True


def _os_unlock(fd: int) -> None:
    if sys.platform == "win32":
        import msvcrt

        os.lseek(fd, _WINDOWS_OFFSET, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_UN)


def _open_lock_file(root: Path) -> int:
    path = fileio.vault_path(root, LOCK_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
    return os.open(path, flags, 0o644)


def _write_details(fd: int, by: str) -> None:
    details = {
        "by": by,
        "pid": os.getpid(),
        "host": socket.gethostname(),
        "since": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    data = json.dumps(details, sort_keys=True).encode("utf-8")
    os.ftruncate(fd, 0)
    os.lseek(fd, 0, os.SEEK_SET)
    os.write(fd, data)


def holder(root: Path) -> dict[str, Any] | None:
    """Who holds the lock right now, as written in the lock file; None if free or unknown."""
    text = fileio.read_text(root, LOCK_FILE)
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _busy_message(found: dict[str, Any] | None, waited: float) -> str:
    if found is None:
        who = "another writer"
    else:
        who = (
            f"{found.get('by', 'another writer')} (process {found.get('pid', '?')} on "
            f"{found.get('host', '?')}, since {found.get('since', '?')})"
        )
    return (
        f"the vault is being changed by {who}; waited {waited:.1f} s and changed nothing. "
        "Try again in a moment"
    )


# ------------------------------------------------------------------------------- public API


@contextmanager
def vault_lock(root: Path, *, by: str = "engine", timeout: float | None = None) -> Iterator[None]:
    """Hold the vault's write lock for the duration of the block.

    Reentrant within a thread. Raises LockBusyError if the lock isn't free within `timeout`
    seconds (default DEFAULT_TIMEOUT), and LockUnsupportedError on file systems without locks.
    """
    wait = DEFAULT_TIMEOUT if timeout is None else timeout
    deadline = time.monotonic() + wait
    entry = _entry(root)
    if not entry.rlock.acquire(timeout=max(wait, 0)):
        raise LockBusyError(_busy_message(holder(root), wait), holder(root))
    try:
        if entry.depth == 0:
            entry.fd = _acquire_os(root, by, deadline, wait)
        entry.depth += 1
        try:
            yield
        finally:
            entry.depth -= 1
            if entry.depth == 0 and entry.fd is not None:
                fd, entry.fd = entry.fd, None
                try:
                    os.ftruncate(fd, 0)
                    _os_unlock(fd)
                finally:
                    os.close(fd)
    finally:
        entry.rlock.release()


def _acquire_os(root: Path, by: str, deadline: float, wait: float) -> int:
    fd = _open_lock_file(root)
    try:
        while not _try_os_lock(fd):
            if time.monotonic() >= deadline:
                found = holder(root)
                raise LockBusyError(_busy_message(found, wait), found)
            time.sleep(_POLL)
        _write_details(fd, by)
    except BaseException:
        os.close(fd)
        raise
    return fd


def is_held(root: Path) -> bool:
    """Whether this process (any thread) currently holds the lock for this vault."""
    with _registry_guard:
        entry = _registry.get(_key(root))
    return entry is not None and entry.depth > 0
