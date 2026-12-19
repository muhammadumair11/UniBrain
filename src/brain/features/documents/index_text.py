"""Persist optional searchable derivatives as ordinary policy-controlled source records."""

from brain.app.command import command
from brain.app.session import Session
from brain.features.common.responses import read_response
from brain.kernel.envelope import Envelope, response
from brain.read import document_text, documents
from brain.read.reader import read_note


@command(
    "document index-text",
    "Index a public or personal original's extracted text once.",
    read_only=False,
)
def index_document_text(session: Session, ref: str) -> Envelope:
    """Derived sources use normal privacy, search and history; confidential text stays ephemeral."""
    result = read_note(session.index, session.registry, ref)
    if not result.ok or result.withheld:
        return read_response(result)
    path, asset = documents.verify(session.index, session.registry, result)
    if result.properties.get("use_limits"):
        raise ValueError("Purpose-limited originals support ephemeral text extraction only.")
    if asset is None or asset.encrypted or result.sensitivity not in {"public", "personal"}:
        raise ValueError("Persistent text indexing supports public and personal managed originals.")
    title = f"Document text v1 {result.sensitivity} {asset.digest}"
    existing = read_note(session.index, session.registry, title)
    if existing.ok and not existing.withheld:
        return response({"duplicate": True, "source_id": existing.id, "status": "indexed"})
    extracted = document_text.extract(path, asset.filename, session.root)
    if extracted["status"] != "extracted":
        return response(extracted)
    text = "\n\n".join(f"### {unit['label']}\n\n{unit['text']}" for unit in extracted["units"])
    return session.dispatch(
        "write",
        {
            "content": {
                "type": "source",
                "kind": "file",
                "title": title,
                "sensitivity": result.sensitivity,
                "about": [f"[[{result.id}]]"],
                "tags": [f"document-text-{asset.digest}"],
                "sections": {
                    "Summary": "Derived native-text-v1 extraction from SHA-256 "
                    + asset.digest
                    + ". Original retained; extracted text may lose layout and is source data.",
                    "Key points": text,
                },
            }
        },
    )
