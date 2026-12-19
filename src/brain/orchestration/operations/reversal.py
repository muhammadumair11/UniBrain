"""Stop a task, or propose undoing its committed changes for chat review."""

from __future__ import annotations

from typing import Any

from brain.agency import policy
from brain.agency.operation_store import _save, load
from brain.history import changelog
from brain.history.changelog import FileChange
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.kernel.notes.note import Note
from brain.orchestration.call_session import CallSession
from brain.read import reader
from brain.write import gateway, queue


def cancel(
    session: CallSession, identifier: str, *, superseded_by: str | None = None
) -> dict[str, Any]:
    with vault_lock(session.root, by=session.actor):
        plan = load(session.root, identifier, session.actor)
        for proposal in queue.list_proposals(session.root):
            if proposal.details.get("operation_id") == identifier:
                queue.cancel(session.root, proposal.id, by=session.actor)
        plan["status"] = "superseded" if superseded_by else "cancelled"
        plan["superseded_by"] = superseded_by
        _save(session.root, plan, session.actor, session.current().consent)
        return plan


def undo(session: CallSession, identifier: str) -> queue.Proposal:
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
                    visible = reader.read_note(session.index, session.registry, item.path)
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
        gateway.assess(session.index, op="undo", by=session.actor, files=files, details=details)
        return queue.propose(
            session.root,
            op="operation_undo",
            by=session.actor,
            files=files,
            note_id=None,
            details=details,
            summary="Undo task: " + history[0].op,
            context=session.current(),
        )
