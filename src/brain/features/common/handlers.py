"""Handlers other features call directly. Their owning features register them unchanged."""

from typing import Any

from brain.agency import configuration
from brain.app.session import Session
from brain.features.common.responses import write_response
from brain.kernel.envelope import Envelope, failure, message, response
from brain.kernel.io.lock import vault_lock
from brain.read import find, reader
from brain.write import create, edit, queue


def write(
    session: Session, content: str | dict[str, Any], *, dry_run: bool = False, draft: bool = False
) -> Envelope:
    return write_response(
        create.create_note(
            session.unit(),
            session.registry,
            content,
            source=session.actor,
            dry_run=dry_run,
            force_review=draft,
            note_key=session.access.note_key,
        )
    )


def update_field(session: Session, ref: str, name: str, value: Any) -> Envelope:
    return write_response(
        edit.update_field(session.unit(), session.registry, ref, name, value, by=session.actor)
    )


def configuration_propose(session: Session, choices: dict[str, Any], *, reason: str) -> Envelope:
    """Queue supported settings as one exact, structured chat-review proposal."""
    if not reason.strip():
        raise ValueError("Explain why these settings are proposed.")
    with vault_lock(session.root, by=session.actor):
        files = configuration.changes(session.root, choices)
        return propose_settings(session, files, reason=reason)


def propose_settings(session: Session, files: list[Any], *, reason: str) -> Envelope:
    """Queue exact settings files as one configuration proposal for chat review."""
    if not reason.strip():
        raise ValueError("Explain why these settings are proposed.")
    with vault_lock(session.root, by=session.actor):
        from brain.write.gateway import assess

        assess(session.index, op="configuration", by=session.actor, files=files, details={})
        proposed = queue.propose(
            session.root,
            op="configuration",
            by=session.actor,
            files=files,
            note_id=None,
            details={},
            summary=reason,
            context=session.current(),
        )
    return response({"proposal_id": proposed.id, "review": proposed.review, "applied": False})


def search(  # noqa: PLR0913
    session: Session,
    query: str = "",
    *,
    types: list[str] | None = None,
    status: str | None = None,
    tag: str | None = None,
    folder: str | None = None,
    updated_since: str | None = None,
    purpose: str | None = None,
    limit: int = 20,
) -> Envelope:
    result = find.find(
        session.index,
        session.registry,
        query,
        types=tuple(types or ()),
        status=status,
        tag=tag,
        folder=folder,
        updated_since=updated_since,
        purpose=purpose,
        access=session.access,
        limit=limit,
    )
    warnings = (
        [
            message(
                "more-matches",
                "The result limit was reached.",
                "Increase limit or narrow the query.",
            )
        ]
        if result.truncated
        else []
    )
    return response(result, warnings=warnings)


def constitution_show(session: Session, *, purpose: str | None = None) -> Envelope:
    records = session_records(
        session,
        "",
        "constitution",
        ("red_lines", "policy_rules", "priorities", "when_unsure"),
        purpose,
        limit=2,
    )
    if len(records) > 1:
        return failure("policy", "There is more than one constitution.", "Keep one constitution.")
    return response(records[0] if records else None)


def session_records(
    session: Session,
    query: str,
    type_name: str,
    fields: tuple[str, ...],
    purpose: str | None,
    *,
    limit: int,
) -> list[dict[str, Any]]:
    found = find.find(
        session.index, session.registry, query, types=(type_name,), purpose=purpose, limit=limit
    )
    records = []
    for hit in found.hits:
        if hit.withheld:
            continue
        note = reader.read_note(
            session.index, session.registry, hit.id or hit.path, depth="full", purpose=purpose
        )
        if note.ok and not note.withheld:
            records.append(
                {
                    "id": note.id,
                    "title": note.title,
                    "text": note.text,
                    **{
                        field: note.properties[field]
                        for field in fields
                        if field in note.properties
                    },
                }
            )
    return records
