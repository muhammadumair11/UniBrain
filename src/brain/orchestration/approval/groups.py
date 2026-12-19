"""Approve selected independent groups of a proposal; the rest stays pending."""

from __future__ import annotations

import datetime as dt

from brain.agency.permissions import current_files, digest, require_chat
from brain.index.store import Index
from brain.kernel.context import RequestContext
from brain.kernel.io.lock import vault_lock
from brain.kernel.notes.note import Note
from brain.kernel.policy import OWNER
from brain.orchestration.approval.decide import approve, require_delivery
from brain.write.queue.models import Proposal, ProposalStatus, ReviewError
from brain.write.queue.partial import groups
from brain.write.queue.proposals import propose
from brain.write.queue.store import _pending, _require_owner, _save, get


def approve_groups(
    index: Index,
    proposal_id: str,
    selected: list[str],
    *,
    by: str,
    expected_digest: str,
    context: RequestContext | None = None,
) -> list[Proposal]:
    """Approve a selected independent subset, leaving the remainder pending and recoverable."""
    root = index.root
    context = context or RequestContext(by)
    _require_owner(by, context)
    with vault_lock(root, by=by):
        parent = get(root, proposal_id)
        if parent is None or digest(parent.files) != expected_digest:
            raise ReviewError("The displayed batch changed; review again.")
        if by != OWNER:
            require_chat(root, parent, by, expected_digest, context)
            require_delivery(parent)
        if parent.status is ProposalStatus.SUPERSEDED:
            return _resume(index, parent, selected, by, context)
        _pending(root, proposal_id)
        components = groups(root, parent)
        allowed = _selection(components, selected)
        if set(selected) == allowed:
            return [approve(index, proposal_id, by=by, context=context)]
        if not current_files(root, parent.files):
            raise ReviewError("A target changed. Prepare the batch again before splitting it.")
        selected_paths = {p for g in components if g["id"] in selected for p in g["paths"]}
        children: list[Proposal] = []
        for chosen in (True, False):
            paths = {f.path for f in parent.files if (f.path in selected_paths) == chosen}
            children.append(_child(index, parent, paths, chosen, context))
        parent.status = ProposalStatus.SUPERSEDED
        parent.decided_by = by
        parent.decided_at = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        parent.details.update(
            children=[p.id for p in children],
            selected_child=children[0].id,
            selected_groups=sorted(selected),
        )
        parent.reason = "Split into the displayed selected and remaining independent groups."
        _save(root, parent, new=False)
        children[0] = approve(index, children[0].id, by=by, context=context)
        return children


def _selection(components: list[dict[str, object]], selected: list[str]) -> set[str]:
    allowed = {str(g["id"]) for g in components}
    if not selected or len(set(selected)) != len(selected) or set(selected) - allowed:
        raise ReviewError("Choose complete independent groups shown in this batch.")
    return allowed


def _child(
    index: Index, parent: Proposal, paths: set[str], selected: bool, context: RequestContext
) -> Proposal:
    files = [f for f in parent.files if f.path in paths]
    details = {**parent.details, "parent_proposal": parent.id}
    if receipts := details.get("migration_records"):
        ids = {Note.parse(f.after or "").get("id") for f in files}
        details["migration_records"] = {k: v for k, v in receipts.items() if k in ids}
    if not selected:
        details["review_cursor"] = [0, 0]
    summary = parent.summary + (" - selected" if selected else " - remaining")
    info = details.get("migration")
    if isinstance(info, dict):
        details["migration"] = {
            **info,
            "paths": [f.path for f in files],
            "batch_size": len(files),
            "total": len(files),
            "remaining": 0,
            "changes": {k: v for k, v in info.get("changes", {}).items() if k in paths},
        }
        summary = f"Review {len(files)} records from the migration batch."
    return propose(
        index.root,
        op=parent.op,
        by=parent.by,
        files=files,
        note_id=None,
        details=details,
        summary=summary,
        context=context,
    )


def _resume(
    index: Index, parent: Proposal, selected: list[str], by: str, context: RequestContext
) -> list[Proposal]:
    if sorted(selected) != parent.details.get("selected_groups"):
        raise ReviewError("This batch was already split using a different selection.")
    loaded_children = [get(index.root, p) for p in parent.details["children"]]
    if len(loaded_children) != 2 or any(child is None for child in loaded_children):
        raise ReviewError("A split proposal is missing. Inspect history before retrying.")
    selected_id = parent.details["selected_child"]
    for position, child in enumerate(loaded_children):
        if child and child.id == selected_id and child.status is ProposalStatus.PENDING:
            loaded_children[position] = approve(index, child.id, by=by, context=context)
    return [p for p in loaded_children if p]
