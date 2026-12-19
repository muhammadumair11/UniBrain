"""Commands for proposals under review and permission explanations."""

import datetime as dt
from typing import Any, Literal

from brain.agency import permissions, policy
from brain.app.command import command
from brain.app.session import Session
from brain.features.common.responses import missing_proposal, proposal_receipt, proposal_summary
from brain.history import changelog
from brain.kernel import settings as owner_settings
from brain.kernel.envelope import Envelope, failure, json_value, message, response
from brain.kernel.io.lock import vault_lock
from brain.onboarding import cv
from brain.orchestration import approval
from brain.write import create, queue


@command(
    "review list",
    "List proposals visible to this caller (AI sees its own client proposals).",
    "review list --status pending",
)
def review_list(
    session: Session,
    *,
    status: Literal[
        "pending", "applied", "rejected", "stale", "cancelled", "superseded", "expired", "all"
    ] = "pending",
    offset: int = 0,
) -> Envelope:
    if offset < 0:
        raise ValueError("Use a nonnegative proposal offset.")
    selected = None if status == "all" else queue.ProposalStatus(status)
    return response(
        [
            proposal_summary(item)
            for item in queue.list_proposals(session.root, selected)
            if session.owner or item.by == session.actor
        ][offset:]
    )


@command(
    "review show",
    "Show a permitted proposal and its standard review table.",
    "review show p_01EXAMPLE",
)
def review_show(
    session: Session, proposal_id: str, *, offset: int = 0, fragment: int = 0
) -> Envelope:
    if offset < 0 or fragment < 0:
        raise ValueError("Use nonnegative row and character offsets.")
    proposal = queue.get(session.root, proposal_id)
    if proposal and not session.owner and proposal.by != session.actor:
        return missing_proposal(proposal_id)
    if not proposal:
        return missing_proposal(proposal_id)
    if offset or fragment:
        return response(proposal_summary(proposal))
    return response({**json_value(proposal), "proposal_id": proposal.id, "review_complete": True})


@command(
    "review confirm",
    "Record client-attested assent to an eligible displayed proposal.",
    "review confirm p_ID DIGEST yes",
)
def review_confirm(
    session: Session, proposal_id: str, expected_digest: str, confirmation: str
) -> Envelope:
    """Submit explicit assent to a displayed, owner-enabled chat proposal."""
    proposal = approval.confirm_chat(
        session.index,
        proposal_id,
        by=session.actor,
        expected_digest=expected_digest,
        confirmation=confirmation,
        context=session.current(),
    )
    return response(
        {**proposal_receipt(proposal), "reason": proposal.reason},
        change_id=proposal.change_id,
        errors=[
            message(
                "stale-proposal",
                proposal.reason or "Proposal stale.",
                "Prepare and review a fresh proposal.",
            )
        ]
        if proposal.status is not queue.ProposalStatus.APPLIED
        else [],
    )


@command("review cancel", "Withdraw an unexecuted proposal.", "review cancel p_ID")
def review_cancel(session: Session, proposal_id: str) -> Envelope:
    proposal = queue.get(session.root, proposal_id)
    if proposal is None or (not session.owner and proposal.by != session.actor):
        return missing_proposal(proposal_id)
    scope = proposal.details.get("approval_route", {}).get("session_id")
    if not session.owner and scope is not None and scope != session.current().session_id:
        return missing_proposal(proposal_id)
    return response(proposal_receipt(queue.cancel(session.root, proposal_id, by=session.actor)))


@command("permissions show", "Show approval modes and chat scopes.", "permissions show")
def permissions_show(session: Session) -> Envelope:
    from brain.agency.permissions import MODES, load

    values = load(session.root)
    values.pop("chat_types", None)  # legacy field no longer selects approval channels
    if not session.owner:
        values["grants"] = [g for g in values.get("grants", []) if g["actor"] == session.actor]
    return response(
        {
            "modes": list(MODES),
            "cv_fact_types": sorted(cv.FACT_TYPES),
            "session_id": session.permission_session if session.persistent else None,
            "task_id": session.permission_task,
            "settings": values,
            "autonomy": owner_settings.autonomy(session.root),
            "configure": "configuration propose",
            "chat_trust": "Client-attested confirmation; never local owner identity.",
        }
    )


@command("permissions digest", "Show recent permission receipts.", "permissions digest")
def permissions_digest(session: Session, *, limit: int = 20) -> Envelope:
    """On-demand permission receipts, without disclosing note bodies or other clients."""
    if not 1 <= limit <= 100:
        raise ValueError("Choose a limit between 1 and 100.")
    receipts = []
    for change in changelog.read_log(session.root):
        if (session.owner or change.by == session.actor) and change.details.get("approval_channel"):
            receipts.append(
                {
                    "change_id": change.id,
                    "operation": change.op,
                    "channel": change.details["approval_channel"],
                    "grant": change.details.get("permission_grant"),
                    "undo_command": f"undo {change.id}",
                }
            )
    return response({"receipts": receipts[-limit:], "scheduled": False})


@command(
    "permissions context",
    "Select a task or reduce session authority without granting permissions.",
    "permissions context --draft",
)
def permissions_context(
    session: Session,
    *,
    task_id: str | None = None,
    draft: bool = False,
    paused: bool = False,
    purpose: str | None = None,
) -> Envelope:
    """Select a bounded task or reduce session authority; never creates a grant."""
    if not session.persistent:
        return failure(
            "persistent-session-required",
            "This setting needs a persistent client.",
            "Use a persistent MCP session; CLI proposals still support exact review.",
        )
    session.permission_task = task_id
    session.permission_draft = draft
    session.permission_paused = paused
    session.permission_purpose = purpose
    return response(
        {
            "session_id": session.permission_session,
            "task_id": task_id,
            "draft": draft,
            "paused": paused,
        }
    )


@command("permissions explain", "Explain a proposal approval route.", "permissions explain p_ID")
def permissions_explain(session: Session, proposal_id: str) -> Envelope:
    from brain.agency.rules.explain import route

    proposal = queue.get(session.root, proposal_id)
    if proposal is None or (not session.owner and proposal.by != session.actor):
        return missing_proposal(proposal_id)
    return response(route(session.index, proposal))


@command("permissions plan", "Preview routing for a new record.", "permissions plan @record.json")
def permissions_plan(session: Session, content: str | dict[str, Any]) -> Envelope:
    """Read-only preflight for a new record. Execution always re-evaluates authority."""
    from brain.agency import grants
    from brain.write.gateway import assess
    from brain.write.review_format import rows

    with vault_lock(session.root, by=session.actor):
        dry = create.create_note(
            session.unit(), session.registry, content, source=session.actor, dry_run=True
        )
        if not dry.ok or not dry.path or not dry.text:
            return response(None, issues=dry.issues)
        files = [changelog.FileChange(dry.path, None, dry.text)]
        details: dict[str, Any] = {"role": session.role}
        try:
            review, level, _ = assess(
                session.index, op="create", by=session.actor, files=files, details=details
            )
        except policy.PolicyError:
            return response(
                {
                    "mode": "chat",
                    "applied": False,
                    "reason": "Current policy does not permit this AI operation.",
                }
            )
        details["delegation_level"] = level
        context = session.current()
        staged = context.draft or context.paused
        grant = grants.match(session.root, "create", session.actor, files, details, context)
        mode = "automatic"
        if (review and not grant) or staged or "health-entry" in details.get("review_reasons", ()):
            mode = permissions.prepare(
                session.root,
                "create",
                files,
                details,
                dt.datetime.now(dt.UTC),
                session_id=context.session_id,
            )["mode"]
        return response(
            {
                "mode": mode,
                "applied": False,
                "preview_only": True,
                "path": dry.path,
                "grant": grant["id"] if grant and mode == "automatic" else None,
                "review_rows": rows(session.root, files),
                "reason": "Preflight only; the write rechecks current policy.",
            }
        )
