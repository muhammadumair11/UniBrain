"""Persistent dependency-aware tasks over the existing typed command and write contract.

Plans grant no authority. Every ready action is validated by its ordinary handler,
then the same gateway checks its exact changes again when it executes. Recovery
uses committed receipts and queued proposal IDs instead of repeating a write.
"""

import datetime as dt
import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any
from uuid import uuid4

from brain.agency import permissions, policy
from brain.core import fileio
from brain.core.lock import vault_lock
from brain.core.note import Note
from brain.history import changelog
from brain.history.changelog import FileChange
from brain.interfaces.registry import load_registry
from brain.read import reader
from brain.write import gateway, queue

FOLDER = "_brain/operations"
COMMANDS = frozenset({"write", "capture", "append", "update_field", "update_section", "link"})


def fingerprint(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def _path(identifier: str) -> str:
    if not identifier.startswith("o_") or len(identifier) != 34:
        raise ValueError("Invalid operation ID.")
    if any(c not in "0123456789abcdef" for c in identifier[2:]):
        raise ValueError("Invalid operation ID.")
    return f"{FOLDER}/{identifier}.json"


def load(root: Path, identifier: str, actor: str) -> dict[str, Any]:
    raw = fileio.read_text(root, _path(identifier))
    if raw is None:
        raise KeyError(identifier)
    value: dict[str, Any] = json.loads(raw)
    if actor != queue.OWNER and value["actor"] != actor:
        raise KeyError(identifier)
    return value


def _save(root: Path, value: dict[str, Any], actor: str) -> None:
    path = _path(value["id"])
    before = fileio.read_text(root, path)
    after = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if after != before:
        changelog.apply_changes(
            root, op="operation_state", by=actor, files=[FileChange(path, before, after)]
        )


def list_operations(root: Path, actor: str) -> list[dict[str, Any]]:
    folder = fileio.vault_path(root, FOLDER)
    return [
        load(root, p.stem, actor)
        for p in sorted(folder.glob("o_*.json"))
        if actor == queue.OWNER or json.loads(p.read_text(encoding="utf-8"))["actor"] == actor
    ]


def _refresh(root: Path, plan: dict[str, Any]) -> None:
    if any(c.details.get("undo_operation") == plan["id"] for c in changelog.read_log(root)):
        plan["status"] = "undone"
        return
    changes = {
        (c.details.get("action_id"), c.details.get("part_id")): c.id
        for c in changelog.read_log(root)
        if c.details.get("operation_id") == plan["id"]
    }
    proposed: dict[tuple[Any, Any], queue.Proposal] = {}
    for item in queue.list_proposals(root, None):
        if item.details.get("operation_id") == plan["id"]:
            key = (item.details.get("action_id"), item.details.get("part_id"))
            if key not in proposed or not item.details.get("parent_proposal"):
                proposed[key] = item
    for action in plan["actions"]:
        for part in action.get("parts", []):
            key = (action["id"], part["id"])
            parent = (
                queue.get(root, part["proposal_id"])
                if part.get("proposal_id")
                else proposed.get(key)
            )
            if parent and parent.status is queue.ProposalStatus.SUPERSEDED:
                part["status"] = queue.effective_status(root, parent)
            elif key in changes:
                part.update(status="applied", change_id=changes[key])
            elif key in proposed:
                item = proposed[key]
                part.update(status=item.status.value, proposal_id=item.id)
        if action.get("parts"):
            states = {p["status"] for p in action["parts"]}
            action["status"] = (
                "applied"
                if states == {"applied"}
                else (
                    "needs_changes"
                    if states & {"stale", "rejected", "cancelled", "expired", "denied"}
                    else "queued"
                    if "pending" in states
                    else "prepared"
                )
            )
    states = {a["status"] for a in plan["actions"]}
    if plan.get("status") not in {"cancelled", "superseded"}:
        plan["status"] = (
            "completed"
            if states == {"applied"}
            else "needs_changes"
            if "needs_changes" in states
            else "active"
        )
        if plan["status"] == "active" and dt.datetime.now(dt.UTC) >= dt.datetime.fromisoformat(
            plan["expires_at"]
        ):
            plan["status"] = "expired"


def _compile(session: Any, plan: dict[str, Any], action: dict[str, Any]) -> None:
    from brain.interfaces.dispatch import dispatch

    captured: list[dict[str, Any]] = []
    token = gateway.PREVIEW.set(captured)
    runtime = permissions.RUNTIME.get() or {}
    context = permissions.RUNTIME.set(
        {
            **runtime,
            "operation_id": plan["id"],
            "task_id": runtime.get("task_id") or plan["id"],
            "action_id": action["id"],
            "purpose": plan.get("purpose"),
            "method_digest": plan["method_digest"],
        }
    )
    try:
        result = dispatch(session, action["command"], action["arguments"])
    finally:
        gateway.PREVIEW.reset(token)
        permissions.RUNTIME.reset(context)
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


def create(
    session: Any,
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
    pending = []
    ids: set[str] = set()
    for index, action in enumerate(actions):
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
        pending.append(
            {
                **action,
                "id": identifier,
                "depends_on": list(dict.fromkeys(dependencies)),
                "status": "blocked",
            }
        )
    ordered: list[dict[str, Any]] = []
    while pending:
        ready = [a for a in pending if set(a["depends_on"]) <= {i["id"] for i in ordered}]
        if not ready:
            raise ValueError("Dependencies contain a cycle or unknown action.")
        ordered.extend(ready)
        pending = [a for a in pending if a not in ready]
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
        _save(session.root, plan, session.actor)
    return plan


def status(session: Any, identifier: str) -> dict[str, Any]:
    with vault_lock(session.root, by=session.actor):
        plan = load(session.root, identifier, session.actor)
        _refresh(session.root, plan)
        _save(session.root, plan, session.actor)
        return plan


def visible(session: Any, plan: dict[str, Any]) -> dict[str, Any]:
    if session.owner:
        return plan
    for action in plan["actions"]:
        for part in action.get("parts", []):
            for item in part["files"]:
                if fileio.read_text(session.root, item["path"]) is not None:
                    found = reader.read_note(
                        session.root, session.registry, item["path"], purpose=plan.get("purpose")
                    )
                    if not found.ok or found.withheld:
                        return {
                            "id": plan["id"],
                            "status": plan["status"],
                            "redacted": True,
                            "reason": "Task includes currently restricted data.",
                        }
    return plan


def report(session: Any, identifier: str) -> dict[str, Any]:
    plan = status(session, identifier)
    public = visible(session, plan)
    if public.get("redacted"):
        return public
    changes = [
        c for c in changelog.read_log(session.root) if c.details.get("operation_id") == identifier
    ]
    return {
        "id": identifier,
        "title": plan["title"],
        "status": plan["status"],
        "method": plan["method"],
        "manifest_digest": plan["manifest_digest"],
        "actions": [
            {"id": a["id"], "status": a["status"], "depends_on": a["depends_on"]}
            for a in plan["actions"]
        ],
        "changes": [
            {
                "id": c.id,
                "at": c.at,
                "operation": c.op,
                "paths": sorted(c.paths),
                "channel": c.details.get("approval_channel", "automatic"),
            }
            for c in changes
        ],
        "undo": "operations undo " + identifier,
        "scheduled": False,
    }


def run(
    session: Any, identifier: str, expected_digest: str, selected: list[str] | None = None
) -> dict[str, Any]:
    with vault_lock(session.root, by=session.actor):
        plan = load(session.root, identifier, session.actor)
        if plan["actor"] != session.actor or plan["role"] != session.role:
            raise policy.PolicyError("Resume the operation with its original client and role.")
        if plan["manifest_digest"] != expected_digest:
            raise policy.PolicyError("The task manifest changed; inspect the current plan.")
        if plan["status"] in {"cancelled", "superseded", "undone"}:
            raise policy.PolicyError("This task is no longer active.")
        if dt.datetime.now(dt.UTC) >= dt.datetime.fromisoformat(plan["expires_at"]):
            raise policy.PolicyError("The task expired; prepare a new plan.")
        if selected is not None and set(selected) - {a["id"] for a in plan["actions"]}:
            raise ValueError("Selection names an unknown action.")
        _refresh(session.root, plan)
        for action in plan["actions"]:
            if selected is not None and action["id"] not in selected:
                continue
            done = {a["id"] for a in plan["actions"] if a["status"] == "applied"}
            if not set(action["depends_on"]) <= done:
                continue
            if action["status"] == "blocked":
                _compile(session, plan, action)
                # Persist IDs and exact rendered changes before a newly unblocked write.
                _save(session.root, plan, session.actor)
            if action["status"] != "prepared":
                continue
            for part in action["parts"]:
                if part["status"] != "prepared":
                    continue
                files = [FileChange(**f) for f in part["files"]]
                if not permissions.current_files(session.root, files):
                    part.update(status="stale", reason="Targets changed after planning.")
                    continue
                details = {
                    **part["details"],
                    "operation_id": identifier,
                    "action_id": action["id"],
                    "part_id": part["id"],
                    "method_digest": plan["method_digest"],
                    "purpose": plan.get("purpose"),
                }
                context = permissions.RUNTIME.set(
                    {
                        **(permissions.RUNTIME.get() or {}),
                        "task_id": (permissions.RUNTIME.get() or {}).get("task_id") or identifier,
                        "operation_id": identifier,
                        "action_id": action["id"],
                        "method_digest": plan["method_digest"],
                        "purpose": plan.get("purpose"),
                    }
                )
                result = None
                try:
                    registry = load_registry(session.root)
                    if part["type"] not in registry.types:
                        raise policy.PolicyError(
                            "The record type disappeared; prepare a fresh task."
                        )
                    result = gateway.submit(
                        session.root,
                        registry[part["type"]],
                        registry=registry,
                        op=part["op"],
                        by=session.actor,
                        files=files,
                        note_id=part["note_id"],
                        details=details,
                        summary=part["summary"],
                        force_review=part["force_review"],
                    )
                except (gateway.PolicyRefusal, policy.PolicyError) as exc:
                    part.update(status="denied", reason=str(exc))
                except changelog.ConflictError:
                    part.update(status="stale", reason="Targets changed before commit.")
                finally:
                    permissions.RUNTIME.reset(context)
                if result is not None and result.change:
                    part.update(status="applied", change_id=result.change.id)
                elif result is not None and result.proposal:
                    part.update(status="pending", proposal_id=result.proposal.id)
                _save(session.root, plan, session.actor)
            _refresh(session.root, plan)
        _refresh(session.root, plan)
        _save(session.root, plan, session.actor)
        return plan


def cancel(session: Any, identifier: str, *, superseded_by: str | None = None) -> dict[str, Any]:
    with vault_lock(session.root, by=session.actor):
        plan = load(session.root, identifier, session.actor)
        for proposal in queue.list_proposals(session.root):
            if proposal.details.get("operation_id") == identifier:
                queue.cancel(session.root, proposal.id, by=session.actor)
        plan["status"] = "superseded" if superseded_by else "cancelled"
        plan["superseded_by"] = superseded_by
        _save(session.root, plan, session.actor)
        return plan


def undo(session: Any, identifier: str) -> queue.Proposal:
    """Compose a complete inverse, preserving later changes with exact conflict checks."""
    with vault_lock(session.root, by=session.actor):
        load(session.root, identifier, session.actor)
        history = [
            c
            for c in changelog.read_log(session.root)
            if c.details.get("operation_id") == identifier and c.op != "operation_undo"
        ]
        if not history:
            raise ValueError("This operation has no applied changes.")
        inverse: dict[str, FileChange] = {}
        for change in reversed(history):
            for item in change.files:
                current = (
                    inverse[item.path].after
                    if item.path in inverse
                    else fileio.read_text(session.root, item.path)
                )
                if current != item.after:
                    raise changelog.ConflictError(
                        "Later changes prevent a complete operation undo."
                    )
                for text in (item.before, item.after):
                    if text is None:
                        continue
                    fields = Note.parse(text or "").fields()
                    if (
                        item.path.startswith(("_", "."))
                        or not fields.get("type")
                        or fields.get("encrypted")
                        or fields.get("use_limits")
                        or fields.get("sensitivity") in {"confidential", "secret"}
                    ):
                        raise policy.PolicyError(
                            "This grouped reversal needs dedicated owner recovery."
                        )
                if item.after is not None:
                    visible = reader.read_note(session.root, session.registry, item.path)
                    if not visible.ok or visible.withheld:
                        raise policy.PolicyError("Undo target is unavailable to this client.")
                before = inverse[item.path].before if item.path in inverse else item.after
                inverse[item.path] = FileChange(item.path, before, item.before)
        files = [f for f in inverse.values() if f.before != f.after]
        if not files:
            raise ValueError("This task has no net changes to undo.")
        details = {
            "undo_operation": identifier,
            "undo_changes": [c.id for c in history],
            "role": session.role,
        }
        gateway.assess(session.root, op="undo", by=session.actor, files=files, details=details)
        return queue.propose(
            session.root,
            op="operation_undo",
            by=session.actor,
            files=files,
            note_id=None,
            details=details,
            summary="Undo task: " + history[0].op,
        )
