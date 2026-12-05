"""The review queue: changes that wait for the owner's approval.

When the policy says a change needs review, it is not applied. It becomes a **proposal**:

* ``_brain/queue/<id>.json``: the exact change (every file's text before and after), for the
  engine;
* ``_brain/queue/<id>.md``: a readable note for the owner, with what would change as a diff and
  two checkboxes, ``approved`` and ``rejected``, that can be ticked in Obsidian.

**Local approving and rejecting are human-only.** `approve` and `reject` refuse callers
other than the owner. A separate, restricted `confirm_chat` path records client-attested
assent only for exact proposals in owner-enabled chat scopes. It never claims owner identity.
AI may withdraw its own unapplied proposal. An approved
proposal is applied with the same conflict check as any change: if the note changed since the
proposal was made, the proposal becomes **stale** and nothing is written. Making and deciding
proposals runs under the vault write lock, so a proposal can't be decided twice.
"""

from __future__ import annotations

import datetime as dt
import difflib
import json
import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from brain.agency import consent, policy
from brain.core import fileio
from brain.core.ids import is_valid_id, new_id
from brain.core.lock import vault_lock
from brain.core.note import Note
from brain.history.changelog import Change, ConflictError, FileChange, apply_changes

QUEUE_FOLDER = "_brain/queue"
OWNER = "owner"


class ProposalStatus(Enum):
    PENDING = "pending"
    APPLIED = "applied"
    REJECTED = "rejected"
    STALE = "stale"
    CANCELLED = "cancelled"
    SUPERSEDED = "superseded"
    EXPIRED = "expired"


class ReviewError(PermissionError):
    pass


@dataclass
class Proposal:
    id: str
    created: str
    by: str
    op: str
    note_id: str | None
    files: list[FileChange]
    details: dict[str, Any] = field(default_factory=dict)
    summary: str = ""
    status: ProposalStatus = ProposalStatus.PENDING
    decided_by: str | None = None
    decided_at: str | None = None
    reason: str | None = None
    change_id: str | None = None
    review: dict[str, Any] = field(default_factory=dict)

    @property
    def primary_path(self) -> str:
        created = [f.path for f in self.files if f.before is None]
        return created[0] if created else self.files[0].path


def _json_path(proposal_id: str) -> str:
    if (
        len(proposal_id) != 28
        or not proposal_id.startswith("p_")
        or not is_valid_id(proposal_id[2:])
    ):
        raise KeyError("Invalid proposal identifier.")
    return f"{QUEUE_FOLDER}/{proposal_id}.json"


def _note_path(proposal_id: str) -> str:
    return f"{QUEUE_FOLDER}/{proposal_id}.md"


def _save(root: Path, proposal: Proposal, *, new: bool) -> None:
    from brain.write.review_format import presentation

    proposal.review = presentation(root, proposal)
    data = asdict(proposal)
    data["status"] = proposal.status.value
    text = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    for relative, content in (
        (_json_path(proposal.id), text),
        (_note_path(proposal.id), _render(proposal)),
    ):
        if new:
            fileio.write_new(root, relative, content)
        else:
            fileio.replace(root, relative, content)


def _load(root: Path, proposal_id: str) -> Proposal | None:
    text = fileio.read_text(root, _json_path(proposal_id))
    if text is None:
        return None
    data = json.loads(text)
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


def _diff(item: FileChange) -> str:
    before = [] if item.before is None else item.before.splitlines(keepends=True)
    after = [] if item.after is None else item.after.splitlines(keepends=True)
    lines = difflib.unified_diff(
        before, after, fromfile=f"before/{item.path}", tofile=f"after/{item.path}", n=2
    )
    return "".join(line if line.endswith("\n") else line + "\n" for line in lines)


def _render(proposal: Proposal) -> str:
    """The proposal as a note the owner can read and decide on in Obsidian."""
    pending = proposal.status is ProposalStatus.PENDING
    note = Note.parse("")
    for key, value in (
        ("proposal", proposal.id),
        ("status", proposal.status.value),
        ("by", proposal.by),
        ("op", proposal.op),
        (
            "note",
            f"[[{proposal.primary_path[:-3]}]]" if proposal.primary_path.endswith(".md") else None,
        ),
        ("created", proposal.created),
    ):
        if value is not None:
            note.set(key, value)
    lines = [
        f"# Proposal: {proposal.summary or proposal.op}",
        "",
        f"Proposed by **{proposal.by}**. "
        + (
            "Ask your connected assistant to explain these changes and give your "
            "decision in chat. This note is a read-only review copy."
            if pending
            else f"Decided: **{proposal.status.value}**."
        ),
        "",
    ]
    if proposal.review:
        lines += [proposal.review["table_markdown"], ""]
    if proposal.reason:
        lines += [f"Reason: {proposal.reason}", ""]
    for reason in proposal.details.get("review_reasons", []):
        lines += [f"Review reason: {reason}", ""]
    for item in proposal.files:
        action = "create" if item.before is None else "delete" if item.after is None else "change"
        lines += [f"## {action}: {item.path}", "", "```diff", _diff(item).rstrip("\n"), "```", ""]
    return note.render() + "\n" + "\n".join(lines)


# ---------------------------------------------------------------------------------- operations


def propose(
    root: Path,
    *,
    op: str,
    by: str,
    files: list[FileChange],
    note_id: str | None,
    details: dict[str, Any],
    summary: str,
    now: dt.datetime | None = None,
) -> Proposal:
    from brain.agency.configuration import validate_authority, validate_files

    validate_authority(root, files)
    if op == "configuration":
        validate_files(files)
    moment = (now or dt.datetime.now()).astimezone()
    with vault_lock(root, by=by):
        return _propose(root, op, by, files, note_id, details, summary, moment)


def _propose(
    root: Path,
    op: str,
    by: str,
    files: list[FileChange],
    note_id: str | None,
    details: dict[str, Any],
    summary: str,
    moment: dt.datetime,
) -> Proposal:
    from brain.agency.permissions import prepare

    for item in files:  # the same freshness check a change gets, so proposals start valid
        if fileio.read_text(root, item.path) != item.before:
            raise ConflictError(f"{item.path} changed while the proposal was being made; try again")
    proposal = Proposal(
        id="p_" + new_id(timestamp_ms=int(moment.timestamp() * 1000)),
        created=moment.isoformat(timespec="seconds"),
        by=by,
        op=op,
        note_id=note_id,
        files=list(files),
        details={**details, "approval_route": prepare(root, op, files, details, moment)},
        summary=summary,
    )
    _save(root, proposal, new=True)
    return proposal


def get(root: Path, proposal_id: str) -> Proposal | None:
    return _load(root, proposal_id)


def list_proposals(
    root: Path, status: ProposalStatus | None = ProposalStatus.PENDING
) -> list[Proposal]:
    folder = fileio.vault_path(root, QUEUE_FOLDER)
    if not folder.is_dir():
        return []
    found = [p for p in (_load(root, path.stem) for path in sorted(folder.glob("p_*.json"))) if p]
    return [p for p in found if status is None or p.status is status]


def _require_owner(by: str) -> None:
    if by != OWNER and not consent.allowed(by):
        raise ReviewError("Confirm the exact decision in chat before applying it.")


def _pending(root: Path, proposal_id: str) -> Proposal:
    proposal = _load(root, proposal_id)
    if proposal is None:
        raise KeyError(f"no proposal {proposal_id}")
    if proposal.status is not ProposalStatus.PENDING:
        raise ReviewError(f"proposal {proposal_id} is already {proposal.status.value}")
    return proposal


def approve(root: Path, proposal_id: str, *, by: str, now: dt.datetime | None = None) -> Proposal:
    """Apply a pending proposal. Marks it stale (and writes nothing) if the note changed since."""
    _require_owner(by)
    with vault_lock(root, by=by):
        active = consent.CURRENT.get()
        if active and by != OWNER:
            from brain.agency.permissions import digest

            proposal = _pending(root, proposal_id)
            return _approve(
                root,
                proposal_id,
                by,
                now,
                chat_digest=digest(proposal.files),
                confirmation=active["confirmation"],
            )
        return _approve(root, proposal_id, by, now)


def _approve(
    root: Path,
    proposal_id: str,
    by: str,
    now: dt.datetime | None,
    *,
    chat_digest: str | None = None,
    confirmation: str = "",
) -> Proposal:
    from brain.agency.policy import PolicyError
    from brain.write.gateway import assess

    proposal = _pending(root, proposal_id)
    receipt = _committed_receipt(root, proposal.id)
    if receipt is not None:
        if by != OWNER and by != proposal.by:
            raise ReviewError("This approval receipt belongs to another client.")
        proposal.status = ProposalStatus.APPLIED
        proposal.change_id = receipt.id
        proposal.decided_by = receipt.details.get("approved_by")
        proposal.decided_at = receipt.at
        _save(root, proposal, new=False)
        if proposal.op == "configuration":
            from brain.agency.configuration import confirm_onboarding

            confirm_onboarding(root, proposal.files, by=by)
        return proposal
    if chat_digest is not None:
        from brain.agency.permissions import require_chat

        require_chat(root, proposal, by, chat_digest)
    moment = (now or dt.datetime.now()).astimezone()
    try:
        from brain.agency.configuration import validate_authority

        operation_id = proposal.details.get("operation_id")
        if operation_id:
            from brain.agency.operations import load
            from brain.history.changelog import read_log

            task = load(root, operation_id, proposal.by)
            if (
                task["status"] in {"cancelled", "superseded", "expired", "undone"}
                or dt.datetime.now(dt.UTC) >= dt.datetime.fromisoformat(task["expires_at"])
                or any(c.details.get("undo_operation") == operation_id for c in read_log(root))
            ):
                raise PolicyError(
                    "The task stopped or expired; prepare a new task for this action."
                )
        validate_authority(root, proposal.files)
        if proposal.op == "configuration":
            from brain.agency.configuration import validate_files

            validate_files(proposal.files)
        client_plan = None
        if proposal.op == "client_setup":
            from brain.onboarding.client_proposals import validate

            client_plan = validate(root, proposal.files)
        # Check every vault target before any external client configuration is changed.
        for item in proposal.files:
            if fileio.read_text(root, item.path) != item.before:
                raise ConflictError(f"{item.path} changed after review")
        assess(root, op=proposal.op, by=proposal.by, files=proposal.files, details=proposal.details)
        if chat_digest is not None:
            require_chat(root, proposal, by, chat_digest)
        if client_plan is not None:
            from brain.onboarding.clients import _save as save_client

            target, prepared = client_plan
            save_client(target.parent, target.name, prepared["raw"], prepared["updated"])
        try:
            change: Change = apply_changes(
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
                undoes=proposal.details.get("undoes"),
            )
        except Exception:
            if client_plan is not None:
                target, prepared = client_plan
                # Do not overwrite a concurrent external edit during rollback.
                if fileio.read_text(target.parent, target.name) == prepared["updated"]:
                    if prepared["raw"] is None:
                        fileio.vault_path(target.parent, target.name).unlink()
                    else:
                        fileio.replace(target.parent, target.name, prepared["raw"])
            raise
    except (ConflictError, OSError, PolicyError, ValueError) as exc:
        proposal.status = ProposalStatus.STALE
        proposal.reason = f"{exc}. Ask for the change again."
    else:
        proposal.status = ProposalStatus.APPLIED
        proposal.change_id = change.id
        if proposal.op == "operation_undo":
            for pending in list_proposals(root):
                if pending.details.get("operation_id") == proposal.details.get("undo_operation"):
                    cancel(root, pending.id, by=OWNER)
        if proposal.op == "configuration":
            from brain.agency.configuration import confirm_onboarding

            confirm_onboarding(root, proposal.files, by=by)
    proposal.decided_by, proposal.decided_at = by, moment.isoformat(timespec="seconds")
    _save(root, proposal, new=False)
    return proposal


def _clear_assent(confirmation: str) -> bool:
    text = confirmation.strip().casefold()
    agreement = re.match(
        r"^(?:yes|yeah|yep|sure|approved?|i approve|(?:please )?go ahead|"
        r"please proceed|looks good|that(?:'s| is) correct)\b",
        text,
    )
    qualifier = re.search(
        r"\b(?:no|not|don['\u2019]t|wait|hold|unless|except|but|if|only|maybe|later|"
        r"reject|cancel|change|remove)\b|[?\n]",
        text,
    )
    return bool(agreement and not qualifier and len(text) <= 1000)


def confirm_chat(
    root: Path, proposal_id: str, *, by: str, expected_digest: str, confirmation: str
) -> Proposal:
    """Consume client-attested assent; never impersonate an owner approval."""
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
            root,
            proposal_id,
            by,
            None,
            chat_digest=expected_digest,
            confirmation=confirmation.strip(),
        )


def groups(root: Path, proposal: Proposal) -> list[dict[str, Any]]:
    """Connected files are indivisible; internal state/configuration batches never split."""
    from brain.agency.permissions import digest
    from brain.core.catalog import Catalog, Entry
    from brain.core.links import body_links, property_links

    if any(not f.path.endswith(".md") or f.path.startswith(("_", ".")) for f in proposal.files):
        return [{"id": digest(proposal.files), "paths": [f.path for f in proposal.files]}]
    existing = Catalog.scan(root)
    entries = dict(existing.entries)
    for item in proposal.files:
        fields = Note.parse(item.after or item.before or "").fields()
        entries[item.path] = Entry(
            item.path, True, fields.get("id"), str(fields.get("title", "")), fields.get("type")
        )
    catalog = Catalog(list(entries.values()), existing.problems)
    neighbors: dict[str, set[str]] = {f.path: set() for f in proposal.files}
    for item in proposal.files:
        for text in (item.before, item.after):
            note = Note.parse(text or "")
            for link in property_links(note.fields()) + body_links(note.body):
                resolution = catalog.resolve(link, item.path)
                targets = {resolution.path, *resolution.candidates}
                for target in targets & neighbors.keys():
                    if target:
                        neighbors[item.path].add(target)
                        neighbors[target].add(item.path)
    result = []
    unseen = set(neighbors)
    while unseen:
        component, pending = set(), [min(unseen)]
        while pending:
            path = pending.pop()
            if path in component:
                continue
            component.add(path)
            pending.extend(neighbors[path] - component)
        unseen -= component
        files = [f for f in proposal.files if f.path in component]
        result.append({"id": digest(files), "paths": sorted(component)})
    return result


def approve_groups(
    root: Path, proposal_id: str, selected: list[str], *, by: str, expected_digest: str
) -> list[Proposal]:
    """Approve a selected independent subset, leaving the remainder pending and recoverable."""
    from brain.agency.permissions import digest

    _require_owner(by)
    with vault_lock(root, by=by):
        parent = get(root, proposal_id)
        if parent is None or digest(parent.files) != expected_digest:
            raise ReviewError("The displayed batch changed; review again.")
        if parent.status is ProposalStatus.SUPERSEDED:
            if sorted(selected) != parent.details.get("selected_groups"):
                raise ReviewError("This batch was already split using a different selection.")
            loaded_children = [get(root, p) for p in parent.details["children"]]
            selected_id = parent.details["selected_child"]
            for index, child in enumerate(loaded_children):
                if child and child.id == selected_id and child.status is ProposalStatus.PENDING:
                    loaded_children[index] = approve(root, child.id, by=by)
            return [p for p in loaded_children if p]
        _pending(root, proposal_id)
        components = groups(root, parent)
        allowed = {g["id"] for g in components}
        if not selected or set(selected) - allowed:
            raise ReviewError("Choose complete independent groups shown in this batch.")
        if set(selected) == allowed:
            return [approve(root, proposal_id, by=by)]
        selected_paths = {p for g in components if g["id"] in selected for p in g["paths"]}
        children: list[Proposal] = []
        for chosen in (True, False):
            files = [f for f in parent.files if (f.path in selected_paths) == chosen]
            child = propose(
                root,
                op=parent.op,
                by=parent.by,
                files=files,
                note_id=None,
                details={**parent.details, "parent_proposal": parent.id},
                summary=parent.summary + (" — selected" if chosen else " — remaining"),
            )
            children.append(child)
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
        children[0] = approve(root, children[0].id, by=by)
        return children


def renew(root: Path, proposal_id: str, *, by: str, allow_chat: bool = False) -> Proposal:
    with vault_lock(root, by=by):
        if allow_chat:
            _require_owner(by)
        original = get(root, proposal_id)
        if original is None or (by != OWNER and by != original.by):
            raise KeyError(proposal_id)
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
            details={**original.details, "role": policy.ROLE.get()},
            summary=original.summary,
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


def _committed_receipt(root: Path, proposal_id: str) -> Change | None:
    from brain.history.changelog import read_log

    return next((c for c in read_log(root) if c.details.get("proposal") == proposal_id), None)


def reject(
    root: Path,
    proposal_id: str,
    *,
    by: str,
    reason: str | None = None,
    now: dt.datetime | None = None,
) -> Proposal:
    _require_owner(by)
    with vault_lock(root, by=by):
        proposal = _pending(root, proposal_id)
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
        proposal.status = ProposalStatus.CANCELLED
        proposal.decided_by = by
        proposal.decided_at = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        proposal.reason = "Withdrawn before application."
        _save(root, proposal, new=False)
        return proposal


def sync(root: Path, *, by: str, now: dt.datetime | None = None) -> list[Proposal]:
    """Apply the decisions the owner ticked in Obsidian. Returns the proposals decided."""
    _require_owner(by)
    with vault_lock(root, by=by):
        return _sync(root, by, now)


def _sync(root: Path, by: str, now: dt.datetime | None) -> list[Proposal]:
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
            decided.append(approve(root, proposal.id, by=by, now=now))
        elif rejected and not approved:
            decided.append(reject(root, proposal.id, by=by, reason="rejected in Obsidian", now=now))
    return decided
