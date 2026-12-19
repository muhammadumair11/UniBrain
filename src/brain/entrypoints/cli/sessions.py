"""CLI sessions: the state one AI conversation carries between separate CLI calls.

``--session new`` (with ``session_start``) creates a session; later calls pass ``--session ID``
or set ``UNIBRAIN_SESSION``. Each session is a folder beside the installation settings holding
``state.json`` and its own lock, so parallel calls in one session run one at a time.

The file is client input, never a source of authority: the AI can read, edit or drop it. It
stores only an allow-list of fields that give nothing a session-less call could not get. The
caller, owner status, confidential access and unlocked keys are never stored; the caller comes
from the call itself and must match the stored one. ``session_end`` removes the folder.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

from brain.app.session import Session
from brain.interfaces.interaction import ArgumentError
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.onboarding.setup import local

VERSION = 1
NEW = "new"
ID = re.compile(r"cs_[0-9a-f]{32}\Z")
IDLE_SECONDS = 12 * 60 * 60
STATE = "state.json"
FIX = "Run `unibrain --session new session_start` to begin a new session."
# Stored fields and their types: (types, allowed when None).
FIELDS: dict[str, tuple[tuple[type, ...], bool]] = {
    "started": ((bool,), False),
    "role": ((str,), True),
    "mode": ((str,), False),
    "recall": ((list,), False),
    "garden_remaining": ((int,), True),
    "garden_receipts": ((list,), False),
    "permission_session": ((str,), False),
    "permission_task": ((str,), True),
    "permission_draft": ((bool,), False),
    "permission_paused": ((bool,), False),
    "permission_purpose": ((str,), True),
}
MODES = frozenset({"normal", "train", "mirror", "migration"})


def folder() -> Path:
    return local.config_path().parent / "sessions"


def _place(session_id: str) -> Path:
    if not ID.match(session_id):
        raise ArgumentError("Unknown session. " + FIX)
    return folder() / session_id


def _expired(place: Path) -> bool:
    state = place / STATE
    return not state.is_file() or time.time() - state.stat().st_mtime > IDLE_SECONDS


def clean() -> None:
    """Remove sessions idle for longer than ``IDLE_SECONDS``."""
    if folder().is_dir():
        for place in folder().iterdir():
            if place.is_dir() and ID.match(place.name) and _expired(place):
                shutil.rmtree(place, ignore_errors=True)
        links = folder() / "links"  # client conversation -> session, written by client hooks
        for link in links.iterdir() if links.is_dir() else ():
            target = link.read_text(encoding="utf-8", errors="replace").strip()
            if not ID.match(target) or _expired(folder() / target):
                link.unlink(missing_ok=True)


def snapshot(session: Session) -> dict[str, Any]:
    return {
        "started": session.started,
        "role": session.role,
        "mode": session.mode,
        "recall": sorted(session.recall),
        "garden_remaining": session.garden_remaining,
        "garden_receipts": list(session.garden_receipts),
        "permission_session": session.permission_session,
        "permission_task": session.permission_task,
        "permission_draft": session.permission_draft,
        "permission_paused": session.permission_paused,
        "permission_purpose": session.permission_purpose,
    }


def _checked(raw: str, root: Path, actor: str) -> dict[str, Any]:
    data = json.loads(raw)
    if not isinstance(data, dict) or data.keys() != {"version", "actor", "vault", *FIELDS}:
        raise ArgumentError("The session file is damaged. " + FIX)
    if data["version"] != VERSION or data["vault"] != str(root.resolve()):
        raise ArgumentError("This session belongs to another vault or version. " + FIX)
    if data["actor"] != actor:
        raise ArgumentError("This session belongs to another client. " + FIX)
    for name, (kinds, nullable) in FIELDS.items():
        value = data[name]
        if not (value is None and nullable) and (
            not isinstance(value, kinds) or isinstance(value, bool) is not (bool in kinds)
        ):
            raise ArgumentError(f"The session file is damaged ({name}). " + FIX)
    texts = [*data["recall"], *data["garden_receipts"]]
    if data["mode"] not in MODES or not all(isinstance(item, str) for item in texts):
        raise ArgumentError("The session file is damaged. " + FIX)
    return data


def _restore(session: Session, data: dict[str, Any]) -> None:
    from brain.agency import policy
    from brain.kernel.notes.catalog import Catalog

    if data["role"] is not None:
        # The owner may have removed or changed the role since the session started.
        policy.selected_role(session.root, Catalog.scan(session.root), data["role"])
    session.started = data["started"]
    session.role = data["role"]
    session.mode = data["mode"]
    session.recall = set(data["recall"])
    session.garden_remaining = data["garden_remaining"]
    session.garden_receipts = list(data["garden_receipts"])
    session.permission_task = data["permission_task"]
    session.permission_draft = data["permission_draft"]
    session.permission_paused = data["permission_paused"]
    session.permission_purpose = data["permission_purpose"]


def _write(place: Path, session: Session) -> None:
    data = {"version": VERSION, "actor": session.actor, "vault": str(session.root.resolve())}
    text = json.dumps({**data, **snapshot(session)}, indent=2) + "\n"
    if (place / STATE).is_file():
        fileio.replace(place, STATE, text)
    else:
        fileio.write_new(place, STATE, text)
    os.chmod(place / STATE, 0o600)


def _scope(session_id: str, session: Session) -> str:
    """A displayed permission scope cannot itself be used as the CLI session handle."""
    identity = [session_id, session.actor, str(session.root.resolve())]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:32]


def one_shot(root: Path, actor: str, role: str | None) -> Session:
    session = Session(root, actor, role=role)
    if not session.owner:
        session.cli_resume = "cs_" + uuid4().hex
        session.permission_session = _scope(session.cli_resume, session)
    return session


def save_continuation(session: Session, data: Any) -> None:
    """Persist only calls returning a fresh chat decision. Never key by actor alone."""
    key = session.cli_resume
    if not key or not isinstance(data, dict) or data.get("resume_session") != key:
        return
    clean()
    place = _place(key)
    place.mkdir(parents=True, mode=0o700)
    _write(place, session)


@contextmanager
def opened(
    session_id: str, *, root: Path, actor: str, role: str | None, starting: bool
) -> Iterator[tuple[str, Session]]:
    """The session for one call, saved afterwards if it changed; ``new`` creates one.

    A stale or unknown id is refused, except by ``session_start``, which begins a new session
    so an exported old id never blocks the client.
    """
    if session_id == NEW or (starting and _unusable(session_id)):
        clean()
        session_id = "cs_" + uuid4().hex
        place = folder() / session_id
        place.mkdir(parents=True, mode=0o700)
        fresh = True
    else:
        place = _place(session_id)
        if _expired(place):
            raise ArgumentError("This session ended or expired. " + FIX)
        fresh = False
    with vault_lock(place, by=actor):
        session = Session(root, actor, persistent=True, role=role)
        session.permission_session = _scope(session_id, session)
        if not fresh:
            stored = _checked((place / STATE).read_text(encoding="utf-8"), root, actor)
            _restore(session, stored)
            if role is not None:
                session.role = role
        before = None if fresh else snapshot(session)
        yield session_id, session
        if (place / STATE).parent.is_dir() and snapshot(session) != before:
            _write(place, session)


def _unusable(session_id: str) -> bool:
    return not ID.match(session_id) or _expired(folder() / session_id)


def end(session_id: str) -> None:
    """Remove an ended session's folder; its grants stop matching any later call."""
    if ID.match(session_id):
        shutil.rmtree(folder() / session_id, ignore_errors=True)
