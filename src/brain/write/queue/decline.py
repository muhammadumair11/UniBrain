"""Decline a proposal: the owner rejects it, or its proposer withdraws it before it applies."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from brain.kernel.context import RequestContext
from brain.kernel.io.lock import vault_lock
from brain.kernel.policy import OWNER
from brain.write.queue.models import Proposal, ProposalStatus, ReviewError
from brain.write.queue.store import (
    _pending,
    _require_owner,
    _save,
)


def reject(
    root: Path,
    proposal_id: str,
    *,
    by: str,
    context: RequestContext | None = None,
    reason: str | None = None,
    now: dt.datetime | None = None,
) -> Proposal:
    context = context or RequestContext(by)
    _require_owner(by, context)
    with vault_lock(root, by=by):
        proposal = _pending(root, proposal_id)
        # A decline never authorizes a write. No remaining pages need delivery.
        proposal.details.pop("review_cursor", None)
        proposal.status = ProposalStatus.REJECTED
        proposal.reason = reason
        proposal.decided_by = by
        proposal.decided_at = (now or dt.datetime.now()).astimezone().isoformat(timespec="seconds")
        _save(root, proposal, new=False)
        return proposal


def cancel(root: Path, proposal_id: str, *, by: str) -> Proposal:
    """Withdraw an unexecuted proposal without authority to apply it."""
    with vault_lock(root, by=by):
        proposal = _pending(root, proposal_id)
        if by != OWNER and by != proposal.by:
            raise ReviewError("Only the proposer or owner can withdraw this proposal.")
        proposal.details.pop("review_cursor", None)
        proposal.status = ProposalStatus.CANCELLED
        proposal.decided_by = by
        proposal.decided_at = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        proposal.reason = "Withdrawn before application."
        _save(root, proposal, new=False)
        return proposal
