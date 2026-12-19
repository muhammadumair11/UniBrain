"""Native document commands exposed consistently through CLI and MCP."""

from __future__ import annotations

from typing import Any

from brain.app.command import command
from brain.app.session import Session
from brain.features.common.responses import read_response, write_response
from brain.kernel.assets import ImportSpec, filename, needs_copy_decision
from brain.kernel.envelope import Envelope, failure, response
from brain.kernel.io.binary import FsBinaryStore
from brain.read import document_search, documents
from brain.read.reader import read_note
from brain.secrets.document_assets import deliver, encrypted_source
from brain.write import documents as importing


@command(
    "document import",
    "Import an original file and register its document edition.",
    garden="one",
    confidential_read=True,
    read_only=False,
)
def import_document(
    session: Session, path: str, content: dict[str, Any], *, purpose: str | None = None
) -> Envelope:
    """Copy an explicitly supplied document through the common engine write transaction."""
    spec = ImportSpec.model_validate(content)
    source, asset = importing.prepare(session.root, path, spec)
    visible = documents.documents(session.index, session.registry, session.access, purpose)
    same = [
        r
        for r in visible
        if (a := documents.metadata(r))
        and (a.plaintext_digest if a.encrypted else a.digest) == asset.digest
        and a.family == spec.family
        and r.properties.get("edition") == spec.edition
        and r.properties.get("kind") == spec.kind
        and a.variant == spec.variant
        and r.sensitivity == spec.sensitivity
        and (r.properties.get("previous") or None) == spec.previous
        and (r.properties.get("opportunity") or None) == spec.opportunity
    ]
    if same:
        for record in same:
            documents.verify(session.index, session.registry, record)
        return response({"duplicate": True, "documents": [documents.descriptor(r) for r in same]})
    approved = session.current().copy_digest
    if approved and approved != asset.digest:
        return failure("changed-original", "The original changed.", "Review a fresh copy request.")
    if not session.owner and not approved and needs_copy_decision(source):
        from brain.orchestration.chat_actions import prepare

        arguments = {"path": str(source), "content": content, "purpose": purpose}
        return response(prepare(session, "document import", arguments, copy_digest=asset.digest))
    if spec.sensitivity == "confidential":
        if not session.owner or session.access.note_key is None:
            raise ValueError(
                "Encrypted import follows encrypted-note policy: unlock as owner first."
            )
        with encrypted_source(
            source, asset, session.access.note_key, spec.max_bytes, session.root
        ) as (
            src,
            protected,
        ):
            result = importing.import_document(
                session.unit(),
                session.registry,
                FsBinaryStore(session.root),
                src,
                protected,
                importing.attachment_target(session.root, spec, protected),
                spec,
                actor=session.actor,
                note_key=session.access.note_key,
            )
        return write_response(result)
    result = importing.import_document(
        session.unit(),
        session.registry,
        FsBinaryStore(session.root),
        source,
        asset,
        importing.attachment_target(session.root, spec, asset),
        spec,
        actor=session.actor,
    )
    return write_response(result)


@command(
    "document find",
    "Find accessible document editions and native file variants.",
    confidential_read=True,
    read_only=True,
)
def find_documents(
    session: Session,
    filters: dict[str, str] | None = None,
    *,
    purpose: str | None = None,
    query: str = "",
) -> Envelope:
    """Search metadata without revealing whether a hidden document matches."""
    records = documents.documents(session.index, session.registry, session.access, purpose)
    selected = documents.select(records, filters or {})
    if query.strip():
        selected = document_search.search(
            session.index, session.registry, selected, query, session.access, purpose
        )
    return response({"documents": [documents.descriptor(r) for r in selected]})


def _selected(
    session: Session, ref: str | None, filters: dict[str, str], purpose: str | None
) -> list[Any]:
    if ref:
        result = read_note(
            session.index, session.registry, ref, access=session.access, purpose=purpose
        )
        return [result] if result.ok and not result.withheld and result.type == "document" else []
    records = documents.documents(session.index, session.registry, session.access, purpose)
    return documents.select(records, filters, preferred=True)


@command(
    "document get",
    "Retrieve an existing verified original; never regenerate it.",
    confidential_read=True,
    read_only=False,
)
def get_document(
    session: Session,
    ref: str | None = None,
    *,
    filters: dict[str, str] | None = None,
    purpose: str | None = None,
) -> Envelope:
    """Return an exact native file or explicit ambiguity, never select by modification time."""
    selected = _selected(session, ref, filters or {}, purpose)
    if not selected:
        return failure(
            "document-unavailable",
            "No accessible document matches.",
            "Use document find or supply a document ID.",
        )
    if len(selected) != 1:
        return response(
            {"status": "ambiguous", "candidates": [documents.descriptor(r) for r in selected]}
        )
    result = selected[0]
    path, asset = documents.verify(session.index, session.registry, result)
    if result.sensitivity == "confidential":
        if asset is None or not asset.encrypted:
            raise ValueError("Confidential originals require an encrypted asset registration.")
        path = deliver(path, asset, session.confidential, purpose, session.root)
    return response(
        {
            "status": "available",
            "document": documents.descriptor(result),
            "delivery": {
                "kind": "local-file",
                "path": str(path),
                "filename": filename(asset.filename, note_safe=False) if asset else path.name,
            },
            "selection": "explicit-reference" if ref else "scoped-preference-or-unique-match",
        }
    )


@command(
    "document verify",
    "Verify registered original bytes without changing files.",
    confidential_read=True,
    read_only=True,
)
def verify_document(session: Session, ref: str, *, purpose: str | None = None) -> Envelope:
    """Detect missing or modified attachments without repairing over owner edits."""
    result = read_note(session.index, session.registry, ref, access=session.access, purpose=purpose)
    if not result.ok or result.withheld:
        return read_response(result)
    _, asset = documents.verify(session.index, session.registry, result)
    return response(
        {"verified": True, "id": result.id, "asset": asset.model_dump() if asset else None}
    )


@command(
    "document versions",
    "List accessible editions of a document family.",
    confidential_read=True,
    read_only=True,
)
def document_versions(session: Session, family: str, *, purpose: str | None = None) -> Envelope:
    """Show a family without treating historical or submitted copies as current."""
    return find_documents(session, {"family": family}, purpose=purpose)
