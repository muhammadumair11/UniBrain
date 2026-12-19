"""Approve a proposal: owner approval or client-attested chat confirmation, then apply it."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from brain.agency.configuration import validate_authority, validate_files
from brain.agency.operation_store import load as load_operation
from brain.agency.permissions import digest, require_chat
from brain.agency.policy import PolicyError
from brain.history import asset_journal
from brain.history.binary import current as current_file
from brain.history.changelog import Change, ConflictError, apply_changes, read_log
from brain.index.store import Index
from brain.kernel.blocks.plan import clear_assent
from brain.kernel.context import RequestContext
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.kernel.policy import OWNER
from brain.onboarding.confirmations import confirm_onboarding
from brain.onboarding.setup.client_plans import validate as validate_client_plan
from brain.onboarding.setup.clients import save as save_client
from brain.write.gateway import assess
from brain.write.queue.decline import cancel
from brain.write.queue.models import Proposal, ProposalStatus, ReviewError
from brain.write.queue.store import (
    _committed_receipt,
    _pending,
    _require_owner,
    _save,
    list_proposals,
)


def approve(
    index: Index,
    proposal_id: str,
    *,
    by: str,
    context: RequestContext | None = None,
    now: dt.datetime | None = None,
) -> Proposal:
    """Apply a pending proposal. Marks it stale (and writes nothing) if the note changed since.

    Without a context the caller acts with no chat consent, so only the owner may approve.
    """
    root = index.root
    context = context or RequestContext(by)
    _require_owner(by, context)
    with vault_lock(root, by=by):
        active = context.consent
        if active and by != OWNER:
            proposal = _pending(root, proposal_id)
            return _approve(
                index,
                proposal_id,
                by,
                now,
                context,
                chat_digest=digest(proposal.files),
                confirmation=active.confirmation,
            )
        return _approve(index, proposal_id, by, now, context)


def _replay_receipt(
    root: Path, proposal: Proposal, receipt: Change, by: str, context: RequestContext
) -> Proposal:
    """Record a proposal whose change was already committed, without writing it again."""
    if by != OWNER and by != proposal.by:
        raise ReviewError("This approval receipt belongs to another client.")
    proposal.status = ProposalStatus.APPLIED
    proposal.change_id = receipt.id
    proposal.decided_by = receipt.details.get("approved_by")
    proposal.decided_at = receipt.at
    _save(root, proposal, new=False)
    if proposal.op == "configuration":
        confirm_onboarding(root, proposal.files, by=by, consent=context.consent)
    return proposal


def _check_task(root: Path, proposal: Proposal) -> None:
    """Refuse a proposal whose task stopped, expired or was undone."""
    operation_id = proposal.details.get("operation_id")
    if operation_id:
        task = load_operation(root, operation_id, proposal.by)
        if (
            task["status"] in {"cancelled", "superseded", "expired", "undone"}
            or dt.datetime.now(dt.UTC) >= dt.datetime.fromisoformat(task["expires_at"])
            or any(c.details.get("undo_operation") == operation_id for c in read_log(root))
        ):
            raise PolicyError("The task stopped or expired; prepare a new task for this action.")


def _rollback_client(client_plan: tuple[Path, dict[str, Any]] | None) -> None:
    """Restore an external client configuration changed for a proposal that failed."""
    if client_plan is not None:
        target, prepared = client_plan
        # Do not overwrite a concurrent external edit during rollback.
        if fileio.read_text(target.parent, target.name) == prepared["updated"]:
            if prepared["raw"] is None:
                fileio.vault_path(target.parent, target.name).unlink()
            else:
                fileio.replace(target.parent, target.name, prepared["raw"])


def _commit_proposal(
    index: Index,
    proposal: Proposal,
    by: str,
    context: RequestContext,
    moment: dt.datetime,
    chat_digest: str | None,
    confirmation: str,
) -> Change:
    """Check a proposal again and commit its change; raises if it can no longer apply."""
    root = index.root
    _check_task(root, proposal)
    validate_authority(root, proposal.files)
    if proposal.op == "configuration":
        validate_files(proposal.files)
    client_plan = None
    if proposal.op == "client_setup":
        client_plan = validate_client_plan(root, proposal.files)
    # Check every vault target before any external client configuration is changed.
    for item in proposal.files:
        if current_file(root, item.path, item.before, item.after) != item.before:
            raise ConflictError(f"{item.path} changed after review")
    assess(index, op=proposal.op, by=proposal.by, files=proposal.files, details=proposal.details)
    if chat_digest is not None:
        require_chat(root, proposal, by, chat_digest, context)
    if client_plan is not None:
        target, prepared = client_plan
        save_client(target.parent, target.name, prepared["raw"], prepared["updated"])
    try:
        return apply_changes(
            root,
            op=proposal.op,
            by=proposal.by,
            files=proposal.files,
            note_id=proposal.note_id,
            details={
                **proposal.details,
                "proposal": proposal.id,
                "approved_by": by,
                "approval_channel": "chat-client-attested" if chat_digest else "direct-user",
                **({"confirmation": confirmation} if chat_digest else {}),
            },
            now=moment,
            policy="review",
            defer_journal=_journaled(proposal),
            undoes=proposal.details.get("undoes"),
            consent=context.consent,
        )
    except Exception:
        _rollback_client(client_plan)
        raise


def _mark_applied(
    root: Path, proposal: Proposal, change: Change, by: str, context: RequestContext
) -> None:
    """Record the committed change and finish what the applied proposal implies."""
    proposal.status = ProposalStatus.APPLIED
    proposal.change_id = change.id
    if proposal.op == "operation_undo":
        for pending in list_proposals(root):
            if pending.details.get("operation_id") == proposal.details.get("undo_operation"):
                cancel(root, pending.id, by=OWNER)
    if proposal.op == "configuration":
        confirm_onboarding(root, proposal.files, by=by, consent=context.consent)


def _journaled(proposal: Proposal) -> bool:
    return bool(proposal.details.get("migration")) or proposal.op == "undo"


def require_delivery(proposal: Proposal) -> None:
    cursor = proposal.details.get("review_cursor")
    if cursor is not None:
        raise ReviewError(
            f"Review incomplete. Continue review show {proposal.id} "
            f"--offset {cursor[0]} --fragment {cursor[1]} before confirming."
        )


def _approve(
    index: Index,
    proposal_id: str,
    by: str,
    now: dt.datetime | None,
    context: RequestContext,
    *,
    chat_digest: str | None = None,
    confirmation: str = "",
) -> Proposal:
    root = index.root
    if asset_journal.pending(root):
        raise ReviewError("Settle the interrupted transaction with document recover first.")
    proposal = _pending(root, proposal_id)
    receipt = _committed_receipt(root, proposal.id)
    if receipt is not None:
        return _replay_receipt(root, proposal, receipt, by, context)
    if chat_digest is not None:
        require_chat(root, proposal, by, chat_digest, context)
        require_delivery(proposal)
    moment = (now or dt.datetime.now()).astimezone()
    try:
        change = _commit_proposal(index, proposal, by, context, moment, chat_digest, confirmation)
    except (ConflictError, OSError, PolicyError, ValueError) as exc:
        if asset_journal.pending(root):
            raise ReviewError("Run document recover before deciding this proposal again.") from exc
        proposal.status = ProposalStatus.STALE
        proposal.reason = f"{exc}. Ask for the change again."
    else:
        _mark_applied(root, proposal, change, by, context)
    proposal.decided_by, proposal.decided_at = by, moment.isoformat(timespec="seconds")
    _save(root, proposal, new=False)
    if _journaled(proposal) and proposal.status is ProposalStatus.APPLIED:
        asset_journal.finish(root, f"{asset_journal.FOLDER}/{proposal.change_id}.json")
    return proposal


def _clear_assent(confirmation: str) -> bool:
    """Kept for callers of ``approval._clear_assent``; the check lives in the plan block."""
    return clear_assent(confirmation)


def confirm_chat(
    index: Index,
    proposal_id: str,
    *,
    by: str,
    expected_digest: str,
    confirmation: str,
    context: RequestContext,
) -> Proposal:
    """Consume client-attested assent; never impersonate an owner approval."""
    root = index.root
    if not _clear_assent(confirmation):
        raise ReviewError("Ask for clear assent referring to this displayed proposal.")
    with vault_lock(root, by=by):
        proposal = _pending(root, proposal_id)
        route = proposal.details.get("approval_route", {})
        if (
            by == proposal.by
            and route.get("digest") == expected_digest
            and dt.datetime.now(dt.UTC) >= dt.datetime.fromisoformat(route["expires_at"])
            and _committed_receipt(root, proposal.id) is None
        ):
            proposal.status = ProposalStatus.EXPIRED
            proposal.reason = "Chat review expired; renew and review the exact proposal again."
            _save(root, proposal, new=False)
            return proposal
        return _approve(
            index,
            proposal_id,
            by,
            None,
            context,
            chat_digest=expected_digest,
            confirmation=confirmation.strip(),
        )
