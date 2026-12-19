"""Task progress from committed receipts and proposals, and what a client may see of it."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from brain.agency.operation_store import _save, load
from brain.history import changelog
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.orchestration.call_session import CallSession
from brain.read import reader
from brain.write import queue


def _action_status(states: set[str]) -> str:
    """The status of an action from the statuses of its parts."""
    return (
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


def _proposals(root: Path, operation_id: str) -> dict[tuple[Any, Any], queue.Proposal]:
    """The latest proposal for each action part of a task, preferring originals."""
    proposed: dict[tuple[Any, Any], queue.Proposal] = {}
    for item in queue.list_proposals(root, None):
        if item.details.get("operation_id") == operation_id:
            key = (item.details.get("action_id"), item.details.get("part_id"))
            if key not in proposed or not item.details.get("parent_proposal"):
                proposed[key] = item
    return proposed


def _refresh(root: Path, plan: dict[str, Any]) -> None:
    if any(c.details.get("undo_operation") == plan["id"] for c in changelog.read_log(root)):
        plan["status"] = "undone"
        return
    changes = {
        (c.details.get("action_id"), c.details.get("part_id")): c.id
        for c in changelog.read_log(root)
        if c.details.get("operation_id") == plan["id"]
    }
    proposed = _proposals(root, plan["id"])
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
            action["status"] = _action_status({p["status"] for p in action["parts"]})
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


def status(session: CallSession, identifier: str) -> dict[str, Any]:
    with vault_lock(session.root, by=session.actor):
        plan = load(session.root, identifier, session.actor)
        _refresh(session.root, plan)
        _save(session.root, plan, session.actor, session.current().consent)
        return plan


def visible(session: CallSession, plan: dict[str, Any]) -> dict[str, Any]:
    if session.owner:
        return plan
    for action in plan["actions"]:
        for part in action.get("parts", []):
            for item in part["files"]:
                if fileio.read_text(session.root, item["path"]) is not None:
                    found = reader.read_note(
                        session.index, session.registry, item["path"], purpose=plan.get("purpose")
                    )
                    if not found.ok or found.withheld:
                        return {
                            "id": plan["id"],
                            "status": plan["status"],
                            "redacted": True,
                            "reason": "Task includes currently restricted data.",
                        }
    return plan


def report(session: CallSession, identifier: str) -> dict[str, Any]:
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
