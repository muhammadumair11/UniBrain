"""Optional document text extraction follows the same visibility and integrity checks."""

from brain.app.command import command
from brain.app.session import Session
from brain.features.common.responses import read_response
from brain.kernel.envelope import Envelope, response
from brain.read import document_text, documents
from brain.read.reader import read_note
from brain.secrets.document_assets import deliver


@command(
    "document text",
    "Extract bounded text from a verified original locally.",
    confidential_read=True,
    read_only=False,
)
def document_text_command(
    session: Session,
    ref: str,
    *,
    purpose: str | None = None,
    start: int = 0,
    limit: int = 3,
    text_offset: int = 0,
    text_limit: int = 4000,
) -> Envelope:
    """Return explicit extraction status; scanned documents never masquerade as readable text."""
    if start < 0 or text_offset < 0 or not 1 <= limit <= 20 or not 1 <= text_limit <= 20000:
        raise ValueError("Use nonnegative offsets, 1 to 20 units, and 1 to 20000 text characters.")
    result = read_note(session.index, session.registry, ref, access=session.access, purpose=purpose)
    if not result.ok or result.withheld:
        return read_response(result)
    path, asset = documents.verify(session.index, session.registry, result)
    if result.sensitivity == "confidential":
        if asset is None or not asset.encrypted:
            raise ValueError("Confidential extraction requires encrypted storage.")
        path = deliver(path, asset, session.confidential, purpose, session.root)
    try:
        extracted = document_text.extract(
            path, asset.filename if asset else path.name, session.root
        )
    finally:
        if asset and asset.encrypted:
            path.unlink(missing_ok=True)
    units = extracted.get("units", [])
    shown = []
    for unit in units[start : start + limit]:
        text = unit["text"]
        end = text_offset + text_limit
        shown.append(
            {
                "label": unit["label"],
                "text": text[text_offset:end],
                "total_characters": len(text),
                "next_text_offset": end if end < len(text) else None,
            }
        )
    return response(
        {
            "document": documents.descriptor(result),
            **extracted,
            "units": shown,
            "total_units": len(units),
            "next_unit": start + limit if start + limit < len(units) else None,
        }
    )
