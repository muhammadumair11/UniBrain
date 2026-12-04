"""The review queue: changes that wait for the owner's approval.

When the policy says a change needs review, it is not applied. It becomes a **proposal**:

* ``_brain/queue/<id>.json``: the exact change (every file's text before and after), for the
  engine;
* ``_brain/queue/<id>.md``: a readable note for the owner, with what would change as a diff and
  two checkboxes, ``approved`` and ``rejected``, that can be ticked in Obsidian.

**Approving and rejecting are human-only.** `approve` and `reject` refuse any caller
other than the owner, and the MCP server will not offer them to AI clients. An approved
proposal is applied with the same conflict check as any change: if the note changed since the
proposal was made, the proposal becomes **stale** and nothing is written. Making and deciding
proposals runs under the vault write lock, so a proposal can't be decided twice.
"""

from __future__ import annotations

import datetime as dt
import difflib
import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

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
        ("approved", False if pending else proposal.status is ProposalStatus.APPLIED),
        ("rejected", False if pending else proposal.status is ProposalStatus.REJECTED),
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
            "Tick **approved** or **rejected** above, then run `unibrain sync` (or use "
            "`unibrain review approve` / `reject`)."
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
        details=details,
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
    if by != OWNER:
        raise ReviewError("only the owner can approve or reject proposals")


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
    with vault_lock(root, by=by):  # a proposal is decided exactly once
        return _approve(root, proposal_id, by, now)


def _approve(root: Path, proposal_id: str, by: str, now: dt.datetime | None) -> Proposal:
    from brain.agency.policy import PolicyError
    from brain.write.gateway import assess

    proposal = _pending(root, proposal_id)
    moment = (now or dt.datetime.now()).astimezone()
    try:
        from brain.agency.configuration import validate_authority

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
                details={**proposal.details, "proposal": proposal.id, "approved_by": by},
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
        if proposal.op == "configuration":
            from brain.agency.configuration import confirm_onboarding

            confirm_onboarding(root, proposal.files)
    proposal.decided_by, proposal.decided_at = by, moment.isoformat(timespec="seconds")
    _save(root, proposal, new=False)
    return proposal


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
