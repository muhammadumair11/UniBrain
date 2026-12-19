"""Load and save proposals; find pending ones and their committed receipts."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from brain.history.changelog import Change, FileChange
from brain.kernel.blocks.json_store import JsonFolder
from brain.kernel.context import RequestContext
from brain.kernel.envelope import DEFAULT_BYTES, encode
from brain.kernel.io import fileio
from brain.kernel.notes.ids import is_valid_id
from brain.kernel.policy import OWNER
from brain.write.queue.models import QUEUE_FOLDER, Proposal, ProposalStatus, ReviewError
from brain.write.queue.render import _render


def _check(proposal_id: str) -> None:
    if (
        len(proposal_id) != 28
        or not proposal_id.startswith("p_")
        or not is_valid_id(proposal_id[2:])
    ):
        raise KeyError("Invalid proposal identifier.")


RECORDS = JsonFolder(QUEUE_FOLDER, "p_", _check, indent=1)


def _json_path(proposal_id: str) -> str:
    return RECORDS.path(proposal_id)


def _note_path(proposal_id: str) -> str:
    return f"{QUEUE_FOLDER}/{proposal_id}.md"


def _save(root: Path, proposal: Proposal, *, new: bool) -> None:
    from brain.write.review_format import presentation

    proposal.review = presentation(root, proposal)
    if (
        new
        and "parent_proposal" not in proposal.details
        and len(encode(proposal.review)) > DEFAULT_BYTES
    ):
        # A client may disconnect before the first page leaves the command pipeline.
        proposal.details["review_cursor"] = [0, 0]
    data = asdict(proposal)
    data["status"] = proposal.status.value
    text = RECORDS.dumps(data)
    for relative, content in (
        (_json_path(proposal.id), text),
        (_note_path(proposal.id), _render(proposal)),
    ):
        if new:
            fileio.write_new(root, relative, content)
        else:
            fileio.replace(root, relative, content)


def _load(root: Path, proposal_id: str) -> Proposal | None:
    data = RECORDS.read(root, proposal_id)
    if data is None:
        return None
    data["files"] = [FileChange(**item) for item in data["files"]]
    data["status"] = ProposalStatus(data["status"])
    proposal = Proposal(**data)
    route = proposal.details.get("approval_route", {})
    if route.get("mode") in {"local", "owner_only"}:
        route["mode"] = "chat"
        route["reason"] = "Confirm these exact changes in chat."
        if proposal.review.get("approval"):
            proposal.review["approval"]["mode"] = "chat"
    if not proposal.review:
        from brain.write.review_format import presentation

        proposal.review = presentation(root, proposal)
    return proposal


def get(root: Path, proposal_id: str) -> Proposal | None:
    return _load(root, proposal_id)


def list_proposals(
    root: Path, status: ProposalStatus | None = ProposalStatus.PENDING
) -> list[Proposal]:
    found = [p for p in (_load(root, stem) for stem in RECORDS.identifiers(root)) if p]
    return [p for p in found if status is None or p.status is status]


def _require_owner(by: str, context: RequestContext) -> None:
    if by != OWNER and not context.consented(by):
        raise ReviewError("Confirm the exact decision in chat before applying it.")


def _pending(root: Path, proposal_id: str) -> Proposal:
    proposal = _load(root, proposal_id)
    if proposal is None:
        raise KeyError(f"no proposal {proposal_id}")
    if proposal.status is not ProposalStatus.PENDING:
        raise ReviewError(f"proposal {proposal_id} is already {proposal.status.value}")
    return proposal


def _committed_receipt(root: Path, proposal_id: str) -> Change | None:
    from brain.history.changelog import read_log

    return next((c for c in read_log(root) if c.details.get("proposal") == proposal_id), None)
