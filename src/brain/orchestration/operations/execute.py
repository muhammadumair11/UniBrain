"""Run the ready, authorized actions of a task; the rest become chat proposals."""

from __future__ import annotations

import datetime as dt
from typing import Any

from brain.agency import permissions, policy
from brain.agency.operation_store import _save, load
from brain.history import changelog
from brain.history.changelog import FileChange
from brain.kernel.io.lock import vault_lock
from brain.kernel.types.resolve import load_registry
from brain.orchestration.call_session import CallSession
from brain.orchestration.operations.plan import _compile
from brain.orchestration.operations.progress import _refresh
from brain.write import gateway
from brain.write.unit import UnitOfWork


def _check_runnable(
    session: CallSession, plan: dict[str, Any], expected_digest: str, selected: list[str] | None
) -> None:
    """Refuse a task this caller may not resume, or one that is no longer runnable."""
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


def _run_part(
    session: CallSession,
    plan: dict[str, Any],
    identifier: str,
    action: dict[str, Any],
    part: dict[str, Any],
) -> None:
    """Submit one prepared part of an action and record what happened to it."""
    files = [FileChange(**f) for f in part["files"]]
    if not permissions.current_files(session.root, files):
        part.update(status="stale", reason="Targets changed after planning.")
        return
    details = {
        **part["details"],
        "operation_id": identifier,
        "action_id": action["id"],
        "part_id": part["id"],
        "method_digest": plan["method_digest"],
        "purpose": plan.get("purpose"),
    }
    outer = session.current()
    context = outer.with_(
        task_id=outer.task_id or identifier,
        operation_id=identifier,
        action_id=action["id"],
        method_digest=plan["method_digest"],
        purpose=plan.get("purpose"),
    )
    result = None
    try:
        registry = load_registry(session.root)
        if part["type"] not in registry.types:
            raise policy.PolicyError("The record type disappeared; prepare a fresh task.")
        result = UnitOfWork(session.index, context).submit(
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
    if result is not None and result.change:
        part.update(status="applied", change_id=result.change.id)
    elif result is not None and result.proposal:
        part.update(status="pending", proposal_id=result.proposal.id)
    _save(session.root, plan, session.actor, session.current().consent)


def run(
    session: CallSession, identifier: str, expected_digest: str, selected: list[str] | None = None
) -> dict[str, Any]:
    with vault_lock(session.root, by=session.actor):
        plan = load(session.root, identifier, session.actor)
        _check_runnable(session, plan, expected_digest, selected)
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
                _save(session.root, plan, session.actor, session.current().consent)
            if action["status"] != "prepared":
                continue
            for part in action["parts"]:
                if part["status"] != "prepared":
                    continue
                _run_part(session, plan, identifier, action, part)
            _refresh(session.root, plan)
        _refresh(session.root, plan)
        _save(session.root, plan, session.actor, session.current().consent)
        return plan
