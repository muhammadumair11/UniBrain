"""The readable proposal note: a diff per file and the approve or reject boxes."""

from __future__ import annotations

import difflib

from brain.history.changelog import FileChange
from brain.kernel.notes.note import Note
from brain.write.queue.models import Proposal, ProposalStatus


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
