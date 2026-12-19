"""``unibrain client_hook``: what an AI client's session hooks run (Claude Code first).

``session-start`` starts a CLI session, appends ``export UNIBRAIN_SESSION=ID`` to the file in
``CLAUDE_ENV_FILE`` (so every later shell command in the conversation passes it), and prints a
short note the client shows the AI. ``session-end`` ends that session. The client's own session
id, read from the hook's JSON on stdin, links the two, because an end hook may not see variables
set at the start. A hook never blocks the client: problems become a note and exit code 0.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

from brain.app.bus import dispatch
from brain.entrypoints.cli import sessions
from brain.entrypoints.cli.invocation import Invocation
from brain.interfaces.interaction import ArgumentError


def _payload() -> dict[str, Any]:
    try:
        data = json.loads(sys.stdin.read() or "{}") if not sys.stdin.isatty() else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _link(client: str, conversation: str) -> Path:
    key = hashlib.sha256(f"{client}\0{conversation}".encode()).hexdigest()[:32]
    return sessions.folder() / "links" / key


def _start(call: Invocation, actor: str, conversation: str) -> str:
    assert call.root is not None
    with sessions.opened(sessions.NEW, root=call.root, actor=actor, role=None, starting=True) as (
        session_id,
        session,
    ):
        result = dispatch(session, "session_start", {})
    if not result["ok"]:
        sessions.end(session_id)
        errors = result["errors"]
        why = f"{errors[0]['message']} {errors[0].get('fix') or ''}" if errors else ""
        return f"UniBrain is not ready: {why}".strip()
    env_file = os.environ.get("CLAUDE_ENV_FILE")
    if env_file:
        with open(env_file, "a", encoding="utf-8") as stream:
            stream.write(f"export UNIBRAIN_SESSION={session_id}\n")
    if conversation:
        link = _link(actor, conversation)
        link.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        link.write_text(session_id, encoding="utf-8")
    exported = (
        "UNIBRAIN_SESSION is set for this conversation"
        if env_file
        else (f"pass --session {session_id} on later unibrain commands")
    )
    return f"UniBrain session {session_id} started; {exported}. End it with session_end."


def _end(call: Invocation, actor: str, conversation: str) -> str:
    assert call.root is not None
    link = _link(actor, conversation) if conversation else None
    session_id = (
        link.read_text(encoding="utf-8").strip()
        if link and link.is_file()
        else os.environ.get("UNIBRAIN_SESSION", "")
    )
    if not sessions.ID.match(session_id):
        return "No UniBrain session to end."
    try:
        with sessions.opened(
            session_id, root=call.root, actor=actor, role=None, starting=False
        ) as (_, session):
            dispatch(session, "session_end", {})
    except ArgumentError:
        pass  # already ended or expired
    sessions.end(session_id)
    if link:
        link.unlink(missing_ok=True)
    return f"UniBrain session {session_id} ended."


def run(call: Invocation) -> int | None:
    if call.name != "client_hook":
        return None
    actor = f"ai:{call.client or 'claude-code'}"
    conversation = str(_payload().get("session_id") or "")
    try:
        if call.root is None:
            note = "UniBrain has no vault yet. Run `uv run unibrain setup_status`."
        elif call.args["event"] == "session-start":
            note = _start(call, actor, conversation)
        else:
            note = _end(call, actor, conversation)
    except (ArgumentError, OSError, ValueError) as exc:
        note = f"UniBrain hook skipped: {exc}"
    print(note)
    return 0
