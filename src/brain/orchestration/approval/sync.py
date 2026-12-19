"""Apply the decisions the owner ticked on proposal notes in Obsidian."""

from __future__ import annotations

import datetime as dt

from brain.index.store import Index
from brain.kernel.context import RequestContext
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.kernel.notes.note import Note
from brain.orchestration.approval.decide import approve
from brain.write.queue.decline import reject
from brain.write.queue.models import Proposal
from brain.write.queue.store import (
    _note_path,
    _require_owner,
    list_proposals,
)


def sync(index: Index, *, by: str, now: dt.datetime | None = None) -> list[Proposal]:
    """Apply the decisions the owner ticked in Obsidian. Returns the proposals decided."""
    root = index.root
    context = RequestContext(by)
    _require_owner(by, context)
    with vault_lock(root, by=by):
        return _sync(index, by, now, context)


def _sync(
    index: Index, by: str, now: dt.datetime | None, context: RequestContext
) -> list[Proposal]:
    root = index.root
    decided: list[Proposal] = []
    for proposal in list_proposals(root):
        text = fileio.read_text(root, _note_path(proposal.id))
        if text is None:
            continue
        note = Note.parse(text)
        if note.frontmatter_error is not None:
            continue
        approved, rejected = note.get("approved") is True, note.get("rejected") is True
        if approved and not rejected:
            decided.append(approve(index, proposal.id, by=by, now=now, context=context))
        elif rejected and not approved:
            decided.append(
                reject(
                    root,
                    proposal.id,
                    by=by,
                    reason="rejected in Obsidian",
                    now=now,
                    context=context,
                )
            )
    return decided
