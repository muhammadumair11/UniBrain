"""Plan a task: dry-run every action through its ordinary handler and pin the manifest."""

from __future__ import annotations

import datetime as dt
from dataclasses import asdict
from typing import Any
from uuid import uuid4

from brain.agency import permissions
from brain.agency.operation_store import COMMANDS, _save, fingerprint
from brain.kernel.io.lock import vault_lock
from brain.orchestration.call_session import CallSession


def _compile(session: CallSession, plan: dict[str, Any], action: dict[str, Any]) -> None:
    captured: list[dict[str, Any]] = []
    outer = session.current()
    preview = outer.with_(
        operation_id=plan["id"],
        task_id=outer.task_id or plan["id"],
        action_id=action["id"],
        purpose=plan.get("purpose"),
        method_digest=plan["method_digest"],
        preview=captured,
    )
    with session.scoped(preview):
        result = session.dispatch(action["command"], action["arguments"])
    if not result["ok"]:
        action.update(status="needs_changes", errors=result["errors"])
        return
    parts = []
    for index, item in enumerate(captured):
        part = {
            **item,
            "id": str(index),
            "status": "prepared",
            "files": [asdict(f) for f in item["files"]],
        }
        # Random generated IDs/timestamps are retained, not regenerated on execution.
        part["digest"] = permissions.digest(item["files"])
        parts.append(part)
    action.update(parts=parts, status="prepared" if parts else "applied")


def _pending_action(index: int, action: Any, ids: set[str]) -> dict[str, Any]:
    """Validate one requested action and return it as a blocked plan entry."""
    if not isinstance(action, dict) or action.keys() - {
        "id",
        "command",
        "arguments",
        "depends_on",
    }:
        raise ValueError("Each action needs command, arguments, and optional dependencies.")
    identifier = action.get("id", str(index + 1))
    if not isinstance(identifier, str) or not identifier or identifier in ids:
        raise ValueError("Action IDs must be unique strings.")
    if action.get("command") not in COMMANDS or not isinstance(action.get("arguments"), dict):
        raise ValueError("Use supported typed record actions only.")
    dependencies = action.get("depends_on", [])
    if not isinstance(dependencies, list) or any(not isinstance(d, str) for d in dependencies):
        raise ValueError("Dependencies must name action IDs.")
    ids.add(identifier)
    return {
        **action,
        "id": identifier,
        "depends_on": list(dict.fromkeys(dependencies)),
        "status": "blocked",
    }


def _ordered(pending: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order actions so each comes after the actions it depends on."""
    ordered: list[dict[str, Any]] = []
    while pending:
        ready = [a for a in pending if set(a["depends_on"]) <= {i["id"] for i in ordered}]
        if not ready:
            raise ValueError("Dependencies contain a cycle or unknown action.")
        ordered.extend(ready)
        pending = [a for a in pending if a not in ready]
    return ordered


def create(
    session: CallSession,
    actions: list[dict[str, Any]],
    *,
    title: str,
    method: str,
    purpose: str | None = None,
    expires_minutes: int = 60,
) -> dict[str, Any]:
    if not title.strip() or not method.strip() or not 1 <= len(actions) <= 50:
        raise ValueError("Give a task title, method, and 1 to 50 explicit actions.")
    if len(title) > 200 or len(method) > 4000 or not 1 <= expires_minutes <= 1440:
        raise ValueError("Task text or expiry exceeds its limit.")
    ids: set[str] = set()
    pending = [_pending_action(index, action, ids) for index, action in enumerate(actions)]
    ordered = _ordered(pending)
    moment = dt.datetime.now(dt.UTC)
    plan = {
        "version": 1,
        "id": "o_" + uuid4().hex,
        "actor": session.actor,
        "session_id": session.permission_session if session.persistent else None,
        "title": title,
        "method": method,
        "method_digest": fingerprint(method),
        "purpose": purpose,
        "role": session.role,
        "actions": ordered,
        "status": "active",
        "expires_at": (moment + dt.timedelta(minutes=expires_minutes)).isoformat(),
    }
    plan["manifest_digest"] = fingerprint(
        {"actions": actions, "method": method, "purpose": purpose}
    )
    with vault_lock(session.root, by=session.actor):
        paths: dict[str, str] = {}
        for action in ordered:
            if action["depends_on"]:
                continue
            _compile(session, plan, action)
            touched = {f["path"] for p in action.get("parts", []) for f in p["files"]}
            collisions = {paths[p] for p in touched if p in paths}
            if collisions:
                action.update(depends_on=sorted(collisions), status="blocked", parts=[])
            else:
                paths.update({p: action["id"] for p in touched})
        _save(session.root, plan, session.actor, session.current().consent)
    return plan
