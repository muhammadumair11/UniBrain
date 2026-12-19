"""Commands that create and edit records."""

import datetime as dt
import re
from pathlib import Path
from typing import Any, Literal

from brain.app.command import command
from brain.app.session import Session
from brain.features.common import handlers
from brain.features.common.responses import write_response
from brain.history import changelog
from brain.kernel.envelope import Envelope, failure, response
from brain.kernel.io import fileio
from brain.kernel.notes.catalog import (
    Catalog,
)
from brain.read import reader
from brain.write import capture, create, edit

command(
    "write", "Create or propose a note from Markdown or JSON.", "write @draft.md", garden="one"
)(handlers.write)
command(
    "update_field",
    "Set a frontmatter field from a JSON value.",
    "update_field Garden status '\"done\"'",
    edits_ref=True,
    garden="one",
)(handlers.update_field)


@command(
    "append",
    "Append a dated entry under a heading.",
    'append Garden Log "Watered seedlings"',
    edits_ref=True,
    garden="one",
)
def append(
    session: Session, ref: str, heading: str, text: str, *, date: str | None = None
) -> Envelope:
    return write_response(
        edit.append(
            session.unit(),
            session.registry,
            ref,
            heading,
            text,
            by=session.actor,
            date=dt.date.fromisoformat(date) if date else None,
        )
    )


@command(
    "update_section",
    "Replace or create a heading section.",
    'update_section Garden Notes "Water the seeds"',
    edits_ref=True,
    garden="one",
)
def update_section(
    session: Session, ref: str, heading: str, text: str, *, create: bool = False
) -> Envelope:
    result = edit.update_section(
        session.unit(), session.registry, ref, heading, text, by=session.actor, create=create
    )
    return write_response(result)


@command(
    "link",
    "Add a typed relation between notes.",
    "link Water area Garden",
    edits_ref=True,
    link_target="target_ref",
    garden="one",
)
def link(session: Session, ref: str, name: str, target_ref: str) -> Envelope:
    return write_response(
        edit.link(session.unit(), session.registry, ref, name, target_ref, by=session.actor)
    )


@command(
    "rename",
    "Rename a note and update links.",
    'rename Garden "Kitchen Garden"',
    edits_ref=True,
    garden="refuse",
)
def rename(session: Session, ref: str, new_title: str) -> Envelope:
    return write_response(
        edit.rename(session.unit(), session.registry, ref, new_title, by=session.actor)
    )


@command(
    "capture",
    "Capture records and exact owner excerpts, keeping linked review records together.",
    'capture \'[{"type": "idea", "title": "Queues", "statement": "..."}]\'',
    garden="records",
)
def capture_records(
    session: Session,
    records: list[dict[str, Any] | str],
    *,
    origin: str | None = None,
    owner_text: str | None = None,
    excerpts: list[str | None] | None = None,
    draft: bool = False,
) -> Envelope:
    """Capture records, keeping review dependencies and exact excerpts."""
    result = capture.capture(
        session.unit(),
        session.registry,
        records,
        source=session.actor,
        origin=origin,
        owner_text=owner_text,
        excerpts=excerpts,
        draft=draft,
    )
    if not result.ok:
        return response(None, issues=result.issues)
    return response(
        {
            "capture_id": result.capture_id,
            "records": result.records,
            "proposal_id": result.proposal.id if result.proposal else None,
            "review": result.proposal.review if result.proposal else None,
        },
        change_id=result.change.id if result.change else None,
    )


@command(
    "predict",
    "Record a prediction with a probability and review date.",
    'predict Garden "The seeds will sprout" 0.7 2026-12-20 --area Garden',
)
def predict(
    session: Session,
    title: str,
    statement: str,
    probability: float,
    resolve_by: str,
    *,
    area: str | None = None,
) -> Envelope:
    if not 0 <= probability <= 1:
        return failure(
            "probability", "Probability must be between 0 and 1.", "Enter a decimal such as 0.7."
        )
    record = {
        "type": "prediction",
        "title": title,
        "statement": statement,
        "probability": probability,
        "resolve_by": resolve_by,
    }
    if area:
        record["area"] = area if area.startswith("[[") else f"[[{area}]]"
    return handlers.write(session, record)


@command(
    "resolve",
    "Record the outcome of an open prediction.",
    "resolve Garden true",
    edits_ref=True,
    garden="one",
)
def resolve(
    session: Session,
    ref: str,
    outcome: Literal["true", "false", "unresolvable"],
    *,
    resolved_on: str | None = None,
    purpose: str | None = None,
) -> Envelope:
    return write_response(
        edit.resolve_prediction(
            session.unit(),
            session.registry,
            ref,
            outcome,
            by=session.actor,
            resolved_on=dt.date.fromisoformat(resolved_on) if resolved_on is not None else None,
        )
    )


@command(
    "correct",
    "Propose a rule from a correction.",
    'correct "Check the source date" --title "Source dates"',
)
def correct(
    session: Session,
    correction: str,
    *,
    title: str,
    kind: Literal["playbook", "preference"] = "playbook",
    when: str | None = None,
    domain: Literal[
        "communication", "learning", "work", "decisions", "ai", "lifestyle", "other"
    ] = "ai",
    learned_from: str | None = None,
) -> Envelope:
    if not correction.strip() or not title.strip():
        return failure(
            "empty-correction",
            "A correction needs a title and text.",
            "Describe the rule you want UniBrain to remember.",
        )
    fields: dict[str, Any] = {"type": kind, "title": title, "body": correction}
    if kind == "playbook":
        fields.update(when=when or title, steps=[correction])
    else:
        fields.update(domain=domain, statement=correction)
    if learned_from:
        target = reader.read_note(session.index, session.registry, learned_from)
        if not target.ok or target.withheld or not target.path:
            return failure(
                "unavailable-note",
                "The correction source is unavailable.",
                "Choose a readable source note.",
            )
        fields["learned_from" if kind == "playbook" else "evidence"] = [f"[[{target.path[:-3]}]]"]
    return write_response(
        create.create_note(
            session.unit(), session.registry, fields, source=session.actor, force_review=True
        )
    )


@command(
    "outreach_log",
    "Record a message the owner approved and the client sent.",
    'outreach_log "Ali Raza" email "Asked about Kafka" --owner-approved',
)
def outreach_log(
    session: Session,
    recipient: str,
    channel: str,
    summary: str,
    *,
    owner_approved: bool,
) -> Envelope:
    """Record a message the owner approved and the client sent.

    UniBrain never sends anything; the AI client's own tools do, after the owner approves the
    exact recipient, channel and text. This keeps the record of what was sent.
    """
    if not owner_approved:
        return failure(
            "needs-approval",
            "Messages are sent only after the owner approves the exact draft.",
            "Show the owner the recipient, channel and text, and send only after a yes.",
        )
    today = dt.date.today()
    who = recipient if recipient.startswith("[[") else f"[[{recipient}]]"
    name = who.strip("[]").split("|")[-1]
    return write_response(
        create.create_note(
            session.unit(),
            session.registry,
            {
                "type": "action",
                "title": f"Message to {name} by {channel}",
                "date": today.isoformat(),
                "did": summary,
                "channel": channel,
                "with": [who],
            },
            source=session.actor,
        )
    )


@command(
    "migrate competences",
    "Move skill notes to the competence type (owner).",
    "migrate competences --apply",
)
def migrate_competences(session: Session, *, apply: bool = False) -> Envelope:
    """Move `skill` notes to the `competence` type and folder as one undoable change.

    Without `apply` it only lists what would move.
    """
    dry_run = not apply
    target = session.registry.types["competence"].folder
    catalog = Catalog.scan(session.root)
    files: list[changelog.FileChange] = []
    moved = []
    for entry in catalog.notes():
        if entry.type != "skill":
            continue
        raw = fileio.read_text(session.root, entry.path)
        if raw is None:
            continue
        updated = re.sub(r"(?m)^type:\s*skill\s*$", "type: competence", raw, count=1)
        destination = f"{target}/{Path(entry.path).name}"
        if destination != entry.path and fileio.vault_path(session.root, destination).exists():
            destination = entry.path  # keep the file where it is rather than overwrite
        if destination == entry.path:
            files.append(changelog.FileChange(entry.path, raw, updated))
        else:
            files.append(changelog.FileChange(entry.path, raw, None))
            files.append(changelog.FileChange(destination, None, updated))
        moved.append({"from": entry.path, "to": destination})
    if dry_run or not files:
        return response({"notes": moved, "dry_run": dry_run})
    change = changelog.apply_changes(
        session.root,
        op="migrate_competences",
        by=session.actor,
        files=files,
        consent=session.current().consent,
    )
    return response({"notes": moved, "dry_run": False}, change_id=change.id)
