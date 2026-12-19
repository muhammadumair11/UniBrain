"""Explicit preferred versions and recovery commands use the existing policy pipeline."""

from io import StringIO
from typing import get_args

from brain.app.command import command
from brain.app.session import Session
from brain.history import asset_journal
from brain.history.changelog import FileChange, find_change
from brain.kernel.assets import ImportSpec
from brain.kernel.blocks.yaml_text import roundtrip_yaml
from brain.kernel.envelope import Envelope, response
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.read import documents
from brain.read.reader import read_note
from brain.write import document_editions
from brain.write.queue.models import ProposalStatus
from brain.write.queue.store import _save, get


@command(
    "document prefer",
    "Designate a reusable document edition within its family.",
    edits_ref=True,
    garden="one",
)
def prefer_document(session: Session, ref: str) -> Envelope:
    """Change a preference explicitly; importing never silently selects a current CV."""
    chosen = read_note(session.index, session.registry, ref, depth="meta", access=session.access)
    if not chosen.ok or chosen.withheld or chosen.type != "document":
        raise ValueError("Select an accessible document edition.")
    records = documents.documents(session.index, session.registry, session.access, None)
    texts = []
    for record in records:
        if documents.metadata(record) and record.path:
            text = fileio.read_text(session.root, record.path)
            if text is not None:
                texts.append((record.path, text))
    with vault_lock(session.root, by=session.actor):
        submission = document_editions.prefer(
            session.unit(),
            session.registry,
            chosen.path or "",
            texts,
            actor=session.actor,
            note_key=session.access.note_key,
        )
    return response(
        {
            "changed": submission.change is not None,
            "proposal_id": submission.proposal.id if submission.proposal else None,
            "review": submission.proposal.review if submission.proposal else None,
        },
        change_id=submission.change.id if submission.change else None,
    )


@command(
    "document recover", "Recover interrupted native asset transactions.", requires_confirmation=True
)
def recover_documents(session: Session) -> Envelope:
    """Settle interrupted transactions without overriding subsequent owner edits."""

    def reconcile(identifier: str) -> None:
        receipt = find_change(session.root, identifier)
        if receipt is None:
            raise ValueError("The committed receipt is missing. Review history before retrying.")
        proposal = get(session.root, receipt.details["proposal"])
        if not proposal or tuple(proposal.files) != receipt.files or proposal.by != receipt.by:
            raise ValueError(
                "The proposal no longer matches the receipt. Preserve both for review."
            )
        if proposal.change_id and proposal.change_id != receipt.id:
            raise ValueError("This proposal points to another change. Review history.")
        proposal.status = ProposalStatus.APPLIED
        proposal.change_id = receipt.id
        proposal.decided_by = receipt.details.get("approved_by")
        proposal.decided_at = receipt.at
        proposal.reason = None
        _save(session.root, proposal, new=False)

    settled = asset_journal.recover(session.root, by=session.actor, reconcile=reconcile)
    return response({"transactions": settled})


@command("document schema", "Inspect native document registration schema readiness.")
def document_schema(session: Session) -> Envelope:
    """Report whether this vault supports native asset metadata without changing it."""
    return response(
        {
            "ready": "asset" in session.registry["document"].fields,
            "next_action": "Use document schema-upgrade if the asset field is missing.",
        }
    )


@command(
    "document schema-upgrade",
    "Add the optional native asset field to an existing document type.",
    requires_confirmation=True,
)
def upgrade_document_schema(session: Session) -> Envelope:
    """Preserve vault customizations while adding the reviewed optional field."""
    relative = "_brain/types/document.yaml"
    text = fileio.read_text(session.root, relative)
    if text is None:
        raise ValueError("The vault document type is missing; repair the vault first.")
    yaml = roundtrip_yaml()
    data = yaml.load(text)
    fields = data.setdefault("fields", {})
    fields.setdefault(
        "asset",
        {
            "kind": "map",
            "description": "Versioned native asset identity and registration metadata",
        },
    )
    values = fields.get("kind", {}).get("values", [])
    for kind in get_args(ImportSpec.model_fields["kind"].annotation):
        if kind not in values:
            values.append(kind)
    output = StringIO()
    yaml.dump(data, output)
    if output.getvalue() == text:
        return response({"changed": False})
    result = session.unit().submit(
        session.registry["document"],
        registry=session.registry,
        op="update_field",
        by=session.actor,
        files=[FileChange(relative, text, output.getvalue())],
        note_id=None,
        details={"type": "document", "field": "asset-schema"},
        summary="Add optional native document metadata field",
    )
    return response(
        {"changed": result.change is not None},
        change_id=result.change.id if result.change else None,
    )
