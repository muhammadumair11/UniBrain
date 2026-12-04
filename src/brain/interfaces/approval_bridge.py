"""A narrow file mailbox for sandboxed clients to request an owner-hosted review UI.

The helper opens only its own loopback review page. Requests never contain URLs,
passwords, executable commands, approval decisions, or filesystem destinations.
"""

import json
import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from typing import Any
from uuid import uuid4

from brain.core import fileio
from brain.core.lock import vault_lock
from brain.secrets import store
from brain.write import queue

DISCOVERY = "_brain/runtime/approval-center.json"
REQUEST = "_brain/runtime/approval-request.json"
PROTOCOL = 1


def read(root: Path, path: str = DISCOVERY) -> dict[str, Any]:
    try:
        raw = fileio.read_text(root, path)
        if raw is None or len(raw) > 5000:
            return {}
        result = json.loads(raw)
        return result if isinstance(result, dict) else {}
    except (ValueError, OSError):
        return {}


def write(root: Path, path: str, values: dict[str, Any]) -> None:
    text = json.dumps(values, ensure_ascii=True)
    if fileio.read_text(root, path) is None:
        fileio.write_new(root, path, text)
    else:
        fileio.replace(root, path, text)


def recent(stamp: Any, seconds: int = 10) -> bool:
    return (
        isinstance(stamp, int | float)
        and not isinstance(stamp, bool)
        and 0 <= time.time() - stamp < seconds
    )


def active(root: Path) -> bool:
    state = read(root)
    return (
        state.get("owner_service") is True
        and state.get("protocol") == PROTOCOL
        and recent(state.get("heartbeat"))
    )


def request(root: Path, proposal_id: str) -> dict[str, Any]:
    if proposal_id and queue.get(root, proposal_id) is None:
        raise KeyError(proposal_id)
    with vault_lock(root, by="review-request"):
        identifier = uuid4().hex
        write(
            root,
            REQUEST,
            {"version": 1, "id": identifier, "proposal_id": proposal_id, "created": time.time()},
        )
    return {
        "launch_requested": True,
        "reused": True,
        "request_id": identifier,
        "next_action": "Review in your local browser. The owner service opens the page; "
        "unlock privately if needed, then the assistant checks the proposal result.",
    }


def publish(root: Path, center: Any, port: int) -> None:
    with vault_lock(root, by="review-service"):
        write(
            root,
            DISCOVERY,
            {
                "port": port,
                "instance": center.instance,
                "pid": os.getpid(),
                "owner_service": True,
                "protocol": PROTOCOL,
                "heartbeat": time.time(),
                "last_request": center.last_request,
                "last_error": center.last_error,
            },
        )


def consume(root: Path, center: Any, port: int) -> None:
    values = read(root, REQUEST)
    if not values or values.get("id") == center.last_request:
        return
    identifier, focus, created = values.get("id"), values.get("proposal_id"), values.get("created")
    if (
        values.keys() != {"version", "id", "proposal_id", "created"}
        or values["version"] != 1
        or not isinstance(identifier, str)
        or len(identifier) != 32
        or any(c not in "0123456789abcdef" for c in identifier)
        or not isinstance(focus, str)
        or not isinstance(created, int | float)
        or isinstance(created, bool)
        or not 0 <= time.time() - created < 600
    ):
        return
    try:
        if focus and queue.get(root, focus) is None:
            return
    except KeyError:
        return
    center.last_request = identifier
    center.focus = focus
    try:
        opened = webbrowser.open(f"http://127.0.0.1:{port}/?proposal={focus}")
        center.last_error = "" if opened else "Browser launch was not confirmed."
    except OSError:
        center.last_error = "Could not open the browser."


def start(root: Path) -> dict[str, Any]:
    """Called only from owner CLI/setup. Starting this helper grants no approval authority."""
    if fileio.read_text(root, store.CONFIG) is None:
        raise ValueError("Complete local master-password setup first.")
    with vault_lock(root, by="review-service-start"):
        if active(root):
            return {"owner_service": "ready"}
        pending = read(root)
        if recent(pending.get("starting_at")):
            return {"owner_service": "starting"}
        write(root, DISCOVERY, {"starting_at": time.time(), "owner_service": True})
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "brain.interfaces.approval_center",
                str(root.resolve()),
                "",
                "--owner-service",
                "--background",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
            close_fds=True,
            start_new_session=os.name != "nt",
        )
    return {"owner_service": "starting"}


def status(root: Path) -> dict[str, Any]:
    state = read(root)
    return {
        "state": "ready"
        if active(root)
        else "starting"
        if recent(state.get("starting_at"))
        else "stopped",
        "last_request": state.get("last_request"),
        "last_error": state.get("last_error"),
        "owner_action": "If stopped, start unibrain approval_service --background once "
        "in your own terminal, or rerun local setup. Routine decisions then use the browser.",
    }
