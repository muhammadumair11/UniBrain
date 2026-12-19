"""Multi-step operations, maintenance plans and chat action decisions."""

import time
from typing import Any

from brain.agency import permissions, policy
from brain.app.command import command
from brain.app.session import Session
from brain.features.common.responses import proposal_receipt, proposal_summary
from brain.kernel.envelope import Envelope, message, response
from brain.kernel.io.lock import vault_lock
from brain.orchestration import approval, operations
from brain.write import queue


@command(
    "operations plan",
    "Prepare a dependency-aware task; grants no authority.",
    "operations plan @actions.json 'Task title' 'Reviewed method'",
)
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


@command("operations show", "Show resumable task progress.", "operations show o_ID")
def show(session: Session, operation_id: str) -> Envelope:
    return response(operations.visible(session, operations.status(session, operation_id)))


@command("operations list", "List this client's tasks.", "operations list")
def list_tasks(session: Session) -> Envelope:
    return response(
        [
            {"id": p["id"], "status": p["status"], "title": p["title"]}
            for p in operations.list_operations(session.root, session.actor)
        ]
    )


@command(
    "operations run",
    "Execute authorized ready actions; queue others.",
    "operations run o_ID DIGEST",
)
def run(
    session: Session, operation_id: str, expected_digest: str, *, selected: list[str] | None = None
) -> Envelope:
    return response(
        operations.visible(
            session, operations.run(session, operation_id, expected_digest, selected)
        )
    )


@command(
    "operations cancel", "Stop a task and cancel its pending proposals.", "operations cancel o_ID"
)
def cancel(session: Session, operation_id: str) -> Envelope:
    return response(operations.visible(session, operations.cancel(session, operation_id)))


@command("operations report", "Return grouped receipts for a task.", "operations report o_ID")
def report(session: Session, operation_id: str) -> Envelope:
    return response(operations.report(session, operation_id))


@command(
    "operations undo",
    "Preview a conflict-checked task reversal for chat review.",
    "operations undo o_ID",
)
def undo(session: Session, operation_id: str) -> Envelope:
    return response(proposal_summary(operations.undo(session, operation_id)))


@command(
    "operations revise",
    "Supersede a task with a new inspected manifest.",
    "operations revise o_ID @actions.json 'Title' 'Method'",
)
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


@command("review renew", "Renew exact changes for fresh review.", "review renew p_ID")
def renew(session: Session, proposal_id: str) -> Envelope:
    renewed = queue.renew(session.root, proposal_id, by=session.actor, context=session.current())
    return response(proposal_summary(renewed))


@command(
    "review wait",
    "Wait briefly for a chat decision without approval credentials.",
    "review wait p_ID --seconds 20",
)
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
                    "proposal": proposal_summary(item),
                    "effective_status": state,
                    "waiting": state == "pending",
                }
            )
        time.sleep(min(0.2, max(0, deadline - time.monotonic())))


@command("permissions matrix", "List command authority and setup boundaries.", "permissions matrix")
def matrix(session: Session) -> Envelope:
    from brain.app import registry
    from brain.onboarding.gate import SETUP_COMMANDS

    gateway_commands = operations.COMMANDS | {"rename", "resolve", "revisit", "predict", "undo"}
    return response(
        {
            "commands": [
                {
                    "name": c.name,
                    "approval": "chat" if c.requires_confirmation else "automatic or chat",
                    "private_credential_input": c.private_input,
                    "during_onboarding": c.name in SETUP_COMMANDS,
                    "checks": "shared_write_gateway"
                    if c.name in gateway_commands
                    else "command_specific",
                    "description": c.description,
                }
                for c in registry.engine_commands().values()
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


@command(
    "permissions rules",
    "List the write-policy rules in order and how each type routes now.",
    "permissions rules",
)
def permission_rules(session: Session) -> Envelope:
    from brain.agency.rules import explain

    return response(explain.matrix(session.root))


@command(
    "maintenance plan",
    "Preview an exact reset or disconnect for approval in chat.",
    "maintenance plan content",
)
def maintenance_plan(session: Session, scope: str) -> Envelope:
    from brain.orchestration.chat_actions import prepare

    return response(prepare(session, "maintenance", {"scope": scope}))


@command("maintenance attachments", "Preview removing explicit, unreferenced attachments in chat.")
def maintenance_attachments(session: Session, paths: list[str]) -> Envelope:
    import json

    from brain.orchestration.chat_actions import prepare

    return response(prepare(session, "maintenance", {"scope": "attachments:" + json.dumps(paths)}))


@command("maintenance record", "Preview removing a record or its historical copies in chat.")
def maintenance_record(session: Session, ref: str, *, forget: bool = False) -> Envelope:
    from brain.orchestration.chat_actions import prepare

    return response(
        prepare(session, "maintenance", {"scope": "record", "ref": ref, "forget": forget})
    )


@command("maintenance records", "Preview removing several exact records in one chat decision.")
def maintenance_records(session: Session, refs: list[str]) -> Envelope:
    from brain.orchestration.chat_actions import prepare

    return response(prepare(session, "maintenance", {"scope": "records", "refs": refs}))


@command("action list", "List this client's pending or completed chat command decisions.")
def action_list(session: Session) -> Envelope:
    import json

    from brain.orchestration.chat_actions import action_store, visible

    actions = []
    for path in sorted(action_store().glob("a_*.json")):
        if path.is_symlink():
            continue
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if item.get("actor") == session.actor and item.get("root") == str(session.root.resolve()):
            actions.append(visible(item))
    return response({"actions": actions[-50:]})


@command(
    "maintenance recover",
    "Preview recovery of interrupted maintenance in chat.",
    requires_confirmation=True,
)
def maintenance_recover(session: Session) -> Envelope:
    from brain.onboarding import management

    return response(management.recover(consent=session.current().consent))


@command(
    "action decide",
    "Relay the user's chat decision on an exact consequential action.",
    "action decide a_ID DIGEST approve yes",
)
def action_decide(
    session: Session, action_id: str, expected_digest: str, choice: str, confirmation: str
) -> Envelope:
    from brain.orchestration.chat_actions import decide

    return decide(session, action_id, expected_digest, choice, confirmation)


def _already_applied(session: Session, proposal: queue.Proposal) -> bool:
    if proposal.status is not queue.ProposalStatus.SUPERSEDED:
        return False
    identifier = proposal.details.get("selected_child")
    child = queue.get(session.root, identifier) if identifier else None
    return child is not None and child.status is queue.ProposalStatus.APPLIED


def _group_receipts(children: list[queue.Proposal], *, replay: bool) -> Envelope:
    selected = children[0]
    errors = []
    if replay:
        errors.append(
            message(
                "already-applied",
                "This group was already applied. No new changes were made.",
                "Use the original change ID in the receipt to inspect history.",
            )
        )
    elif selected.status is not queue.ProposalStatus.APPLIED:
        errors.append(
            message(
                "stale-proposal",
                selected.reason or "Selection did not apply.",
                "Inspect the children before preparing a fresh proposal.",
            )
        )
    return response(
        [proposal_receipt(item) for item in children],
        change_id=None if replay else selected.change_id,
        errors=errors,
    )


@command(
    "review decide",
    "Approve, reject, request changes or approve selected groups in chat.",
    "review decide p_ID DIGEST approve yes",
)
def review_decide(
    session: Session,
    proposal_id: str,
    expected_digest: str,
    choice: str,
    confirmation: str,
    *,
    groups: list[str] | None = None,
) -> Envelope:
    from brain.features.governance.review import review_confirm

    if choice == "approve" and groups is None:
        return review_confirm(session, proposal_id, expected_digest, confirmation)
    with vault_lock(session.root, by=session.actor):
        proposal = queue.get(session.root, proposal_id)
        if proposal is None:
            raise KeyError(proposal_id)
        permissions.require_chat(
            session.root, proposal, session.actor, expected_digest, session.current()
        )
        if not confirmation.strip():
            raise policy.PolicyError("Relay the user's decision or requested changes.")
        with session.scoped(session.consenting(proposal_id, confirmation)) as context:
            if choice == "approve" and groups is not None:
                if not approval._clear_assent(confirmation):
                    raise policy.PolicyError("Ask for explicit assent to the selected groups.")
                replay = _already_applied(session, proposal)
                children = approval.approve_groups(
                    session.index,
                    proposal_id,
                    groups,
                    by=session.actor,
                    expected_digest=expected_digest,
                    context=context,
                )
                return _group_receipts(children, replay=replay)
            if choice in {"reject", "rethink", "revise"}:
                reason = ("Changes requested: " if choice != "reject" else "") + confirmation
                return response(
                    proposal_receipt(
                        queue.reject(
                            session.root,
                            proposal_id,
                            by=session.actor,
                            reason=reason,
                            context=context,
                        )
                    )
                )
    raise ValueError("Choose approve, reject or rethink.")
