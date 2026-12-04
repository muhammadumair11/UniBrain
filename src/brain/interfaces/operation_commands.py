"""Typed operation commands, registered in the common CLI/MCP command table."""

import time
from typing import Any

from brain.agency import operations
from brain.core.lock import vault_lock
from brain.interfaces.commands import Command, Session, _proposal_summary
from brain.interfaces.response import Envelope, response
from brain.write import queue


def plan(
    session: Session,
    actions: list[dict[str, Any]],
    title: str,
    method: str,
    *,
    purpose: str | None = None,
    expires_minutes: int = 60,
) -> Envelope:
    value = operations.create(
        session,
        actions,
        title=title,
        method=method,
        purpose=purpose,
        expires_minutes=expires_minutes,
    )
    return response(operations.visible(session, value))


def show(session: Session, operation_id: str) -> Envelope:
    return response(operations.visible(session, operations.status(session, operation_id)))


def list_tasks(session: Session) -> Envelope:
    return response(
        [
            {"id": p["id"], "status": p["status"], "title": p["title"]}
            for p in operations.list_operations(session.root, session.actor)
        ]
    )


def run(
    session: Session, operation_id: str, expected_digest: str, *, selected: list[str] | None = None
) -> Envelope:
    return response(
        operations.visible(
            session, operations.run(session, operation_id, expected_digest, selected)
        )
    )


def cancel(session: Session, operation_id: str) -> Envelope:
    return response(operations.visible(session, operations.cancel(session, operation_id)))


def report(session: Session, operation_id: str) -> Envelope:
    return response(operations.report(session, operation_id))


def undo(session: Session, operation_id: str) -> Envelope:
    return response(_proposal_summary(operations.undo(session, operation_id)))


def revise(
    session: Session,
    operation_id: str,
    actions: list[dict[str, Any]],
    title: str,
    method: str,
    *,
    purpose: str | None = None,
) -> Envelope:
    with vault_lock(session.root, by=session.actor):
        operations.load(session.root, operation_id, session.actor)
        replacement = operations.create(
            session, actions, title=title, method=method, purpose=purpose
        )
        operations.cancel(session, operation_id, superseded_by=replacement["id"])
    return response(operations.visible(session, replacement))


def renew(session: Session, proposal_id: str) -> Envelope:
    return response(_proposal_summary(queue.renew(session.root, proposal_id, by=session.actor)))


def open_center(session: Session) -> Envelope:
    from brain.interfaces.approval_center import launch

    return response(launch(session.root, ""))


def wait_review(session: Session, proposal_id: str, *, seconds: int = 20) -> Envelope:
    if not 0 <= seconds <= 30:
        raise ValueError("Wait between 0 and 30 seconds per check.")
    deadline = time.monotonic() + seconds
    while True:
        item = queue.get(session.root, proposal_id)
        if item is None or (not session.owner and item.by != session.actor):
            raise KeyError(proposal_id)
        state = queue.effective_status(session.root, item)
        if state != "pending" or time.monotonic() >= deadline:
            return response(
                {
                    "proposal": _proposal_summary(item),
                    "effective_status": state,
                    "waiting": state == "pending",
                }
            )
        time.sleep(min(0.2, max(0, deadline - time.monotonic())))


def matrix(session: Session) -> Envelope:
    from brain.interfaces.commands import COMMANDS
    from brain.onboarding.gate import SETUP_COMMANDS

    gateway_commands = operations.COMMANDS | {"rename", "resolve", "revisit", "predict", "undo"}
    return response(
        {
            "commands": [
                {
                    "name": c.name,
                    "owner_only": c.owner_only,
                    "during_onboarding": c.name in SETUP_COMMANDS,
                    "checks": "shared_write_gateway"
                    if c.name in gateway_commands
                    else "command_specific",
                    "description": c.description,
                }
                for c in COMMANDS.values()
            ],
            "precedence": [
                "setup gates",
                "constitution and actor/role restrictions",
                "sensitivity and purpose",
                "protected floors",
                "scoped grant",
                "review channel",
            ],
            "external_tools": "No authority is granted to external connectors.",
        }
    )


def service_status(session: Session) -> Envelope:
    from brain.interfaces.approval_bridge import status

    return response(status(session.root))


def register(commands: dict[str, Command]) -> None:
    definitions = (
        Command(
            "permissions service",
            service_status,
            "Show owner review service availability.",
            "permissions service",
        ),
        Command(
            "permissions open",
            open_center,
            "Open the local owner permission center.",
            "permissions open",
        ),
        Command(
            "permissions matrix",
            matrix,
            "List command authority and setup boundaries.",
            "permissions matrix",
        ),
        Command(
            "review wait",
            wait_review,
            "Wait briefly for a local decision without approval credentials.",
            "review wait p_ID --seconds 20",
        ),
        Command(
            "operations plan",
            plan,
            "Prepare a dependency-aware task; grants no authority.",
            "operations plan @actions.json 'Task title' 'Reviewed method'",
        ),
        Command("operations show", show, "Show resumable task progress.", "operations show o_ID"),
        Command("operations list", list_tasks, "List this client's tasks.", "operations list"),
        Command(
            "operations run",
            run,
            "Execute authorized ready actions; queue others.",
            "operations run o_ID DIGEST",
        ),
        Command(
            "operations cancel",
            cancel,
            "Stop a task and cancel its pending proposals.",
            "operations cancel o_ID",
        ),
        Command(
            "operations revise",
            revise,
            "Supersede a task with a new inspected manifest.",
            "operations revise o_ID @actions.json 'Title' 'Method'",
        ),
        Command(
            "operations report",
            report,
            "Return grouped receipts for a task.",
            "operations report o_ID",
        ),
        Command(
            "operations undo",
            undo,
            "Preview a conflict-checked task reversal for local review.",
            "operations undo o_ID",
        ),
        Command(
            "review renew", renew, "Renew exact changes for fresh review.", "review renew p_ID"
        ),
    )
    commands.update({command.name: command for command in definitions})
