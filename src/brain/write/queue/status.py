"""Effective proposal status, following chains of renewed proposals.

Applying decisions ticked in Obsidian lives in ``brain.orchestration.approval.sync``.
"""

from __future__ import annotations

from pathlib import Path

from brain.write.queue.models import Proposal, ProposalStatus
from brain.write.queue.store import (
    _committed_receipt,
    get,
)


def effective_status(root: Path, proposal: Proposal, depth: int = 0) -> str:
    if depth > 20:
        return "stale"
    if proposal.status is ProposalStatus.PENDING and _committed_receipt(root, proposal.id):
        return "applied"
    if proposal.status is not ProposalStatus.SUPERSEDED:
        return str(proposal.status.value)
    children = [get(root, p) for p in proposal.details.get("children", [])]
    states = {effective_status(root, p, depth + 1) for p in children if p}
    if states == {"applied"}:
        return "applied"
    if "pending" in states:
        return "pending"
    return "stale" if states & {"stale", "expired", "rejected", "cancelled"} else "superseded"
