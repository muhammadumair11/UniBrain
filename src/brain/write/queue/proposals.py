"""Create a proposal, or renew one with the same exact changes for fresh review."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from brain.history.changelog import ConflictError, FileChange
from brain.kernel.context import RequestContext
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.kernel.notes.ids import new_id
from brain.kernel.policy import OWNER
from brain.write.queue.models import Proposal, ProposalStatus, ReviewError
from brain.write.queue.store import _require_owner, _save, get


def propose(  # noqa: PLR0913
    root: Path,
    *,
    op: str,
    by: str,
    files: list[FileChange],
    note_id: str | None,
    details: dict[str, Any],
    summary: str,
    context: RequestContext,
    now: dt.datetime | None = None,
) -> Proposal:
    from brain.agency.configuration import validate_authority, validate_files

    validate_authority(root, files)
    if op == "configuration":
        validate_files(files)
    moment = (now or dt.datetime.now()).astimezone()
    with vault_lock(root, by=by):
        from brain.agency.permissions import prepare

        for item in files:  # the same freshness check a change gets, so proposals start valid
            if fileio.read_text(root, item.path) != item.before:
                raise ConflictError(
                    f"{item.path} changed while the proposal was being made; try again"
                )
        route = prepare(root, op, files, details, moment, session_id=context.session_id)
        proposal = Proposal(
            id="p_" + new_id(timestamp_ms=int(moment.timestamp() * 1000)),
            created=moment.isoformat(timespec="seconds"),
            by=by,
            op=op,
            note_id=note_id,
            files=list(files),
            details={**details, "approval_route": route},
            summary=summary,
        )
        _save(root, proposal, new=True)
        return proposal


def renew(
    root: Path, proposal_id: str, *, by: str, context: RequestContext, allow_chat: bool = False
) -> Proposal:
    with vault_lock(root, by=by):
        if allow_chat:
            _require_owner(by, context)
        original = get(root, proposal_id)
        if original is None or (by != OWNER and by != original.by):
            raise KeyError(proposal_id)
        scope = original.details.get("approval_route", {}).get("session_id")
        if by != OWNER and scope is not None and scope != context.session_id:
            raise ReviewError("Renew this proposal in its original session or prepare a new one.")
        if original.status not in {ProposalStatus.EXPIRED, ProposalStatus.PENDING}:
            raise ReviewError("Only expired or pending proposals can be renewed.")
        if allow_chat:
            from brain.agency.permissions import chat_eligible

            eligible, reason = chat_eligible(root, original.op, original.files, original.details)
            if not eligible:
                raise ReviewError(reason)
        replacement = propose(
            root,
            op=original.op,
            by=original.by,
            files=original.files,
            note_id=original.note_id,
            details={
                **original.details,
                "role": context.role,
                **({"review_cursor": [0, 0]} if "review_cursor" in original.details else {}),
            },
            summary=original.summary,
            context=context,
        )
        if allow_chat:
            replacement.details["approval_route"]["session_id"] = original.details.get(
                "approval_route", {}
            ).get("session_id")
            replacement.details["channel_authorized_by"] = OWNER
            _save(root, replacement, new=False)
        original.status = ProposalStatus.SUPERSEDED
        original.decided_by = by
        original.decided_at = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        original.details["children"] = [replacement.id]
        original.reason = "Renewed; previous assent cannot approve the replacement."
        _save(root, original, new=False)
        return replacement
