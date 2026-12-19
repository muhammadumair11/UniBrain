"""Register native document assets through the ordinary write-policy transaction."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from brain.history.changelog import FileChange
from brain.kernel.assets import Asset, ImportSpec, detect, filename, source_file
from brain.kernel.blocks.digest import sha256_stream
from brain.kernel.io.binary import current_reference, reference
from brain.kernel.ports import BinaryStore
from brain.kernel.types import Registry
from brain.write.create import CreateResult, create_note
from brain.write.gateway import assess
from brain.write.unit import UnitOfWork

_FOLDERS = {
    "cv": "CVs",
    "cover-letter": "Cover Letters",
    "report": "Reports",
    "other": "Other",
    "template": "Templates",
    "certificate": "Certificates",
    "transcript": "Transcripts",
    "reference": "References",
    "application-pack": "Application Packs",
    "statement": "Statements",
}


def attachment_target(root: Path, spec: ImportSpec, asset: Asset) -> str:
    """Keep private metadata out of encrypted paths and number conflicting originals."""
    if spec.sensitivity == "confidential":
        if not asset.encrypted:
            raise ValueError("Encrypt confidential originals before choosing a path.")
        return f"Attachments/Documents/Confidential/{asset.digest}.enc"
    folder = f"Attachments/Documents/{spec.sensitivity.title()}/{_FOLDERS[spec.kind]}"
    name = Path(filename(asset.filename))
    target = f"{folder}/{name.name}"
    number = 1
    expected = reference(asset.digest)
    while current_reference(root, target) not in (None, expected):
        number += 1
        target = f"{folder}/{name.stem} ({number}){name.suffix}"
    return target


def prepare(root: Path, path: str, spec: ImportSpec) -> tuple[Path, Asset]:
    """Validate a supplied file and compute its identity without writing anything."""
    source = source_file(path, root)
    media = detect(source)
    with source.open("rb") as stream:
        digest, size = sha256_stream(stream, limit=spec.max_bytes)
    asset = Asset(
        digest=digest,
        size=size,
        filename=source.name,
        media_type=media,
        family=spec.family,
        variant=spec.variant,
    )
    return source, asset


def import_document(  # noqa: PLR0913
    unit: UnitOfWork,
    registry: Registry,
    store: BinaryStore,
    source: Path,
    asset: Asset,
    target: str,
    spec: ImportSpec,
    *,
    actor: str,
    note_key: bytes | None = None,
) -> CreateResult:
    """Publish original bytes and their typed document record in one policy-checked change."""
    if spec.sensitivity == "confidential" and (not asset.encrypted or note_key is None):
        raise ValueError("Confidential originals require encrypted storage and an unlocked owner.")
    content: dict[str, Any] = {
        "type": "document",
        "title": spec.title,
        "kind": spec.kind,
        "edition": spec.edition,
        "sensitivity": spec.sensitivity,
        "file": f"[[{target}]]",
        "asset": asset.model_dump(),
        "sections": {
            "Summary": spec.summary,
            "Evidence notes": "Original bytes retained and SHA-256 verified on import.",
        },
    }
    if asset.encrypted:
        content["encrypted"] = True
    for key in ("previous", "opportunity"):
        if value := getattr(spec, key):
            content[key] = value
    planned = create_note(unit, registry, content, source=actor, dry_run=True, note_key=note_key)
    if not planned.ok or planned.path is None or planned.text is None:
        return planned
    binary = FileChange(target, None, reference(asset.digest))
    current = current_reference(unit.root, target)
    if current is not None and current != binary.after:
        raise ValueError("The managed attachment was modified; repair it before importing.")
    files = ([] if current else [binary]) + [FileChange(planned.path, None, planned.text)]
    details = {"type": "document", "asset_digest": asset.digest, "asset_size": asset.size}
    if unit.context.role:
        details["role"] = unit.context.role
    # Refused policy must not leave either a binary object or a visible attachment.
    assess(
        unit.index,
        op="create",
        by=actor,
        files=files,
        details=details,
        typedef=registry["document"],
        registry=registry,
    )
    if unit.context.preview is None:
        before = source.stat()
        with source.open("rb") as stream:
            digest, size = store.stage(stream, spec.max_bytes + (64 if asset.encrypted else 0))
        after = source.stat()
        if (
            digest != asset.digest
            or size != asset.size
            or (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size)
        ):
            raise ValueError("The source changed during import; inspect it and retry.")
    submission = unit.submit(
        registry["document"],
        registry=registry,
        op="create",
        by=actor,
        files=files,
        note_id=planned.id,
        details=details,
        summary=f"Import document {spec.title}",
    )
    planned.change, planned.proposal = submission.change, submission.proposal
    planned.written = submission.change is not None
    return planned
