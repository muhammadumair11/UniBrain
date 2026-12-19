"""Transactional preferred-edition selection without changing original byte identity."""

from __future__ import annotations

from typing import Any

from brain.history.changelog import FileChange
from brain.kernel.assets import Asset
from brain.kernel.notes.note import Note
from brain.kernel.types import Registry
from brain.secrets.notes import decrypt_note, encrypt_note, is_encrypted
from brain.write.gateway import Submission
from brain.write.unit import UnitOfWork


def _note(text: str, actor: str, key: bytes | None) -> Note:
    note = Note.parse(text)
    if is_encrypted(note):
        if actor != "owner" or key is None:
            raise ValueError("Encrypted edition changes require the unlocked owner.")
        return decrypt_note(note, key)
    return note


def prefer(
    unit: UnitOfWork,
    registry: Registry,
    selected: str,
    records: list[tuple[str, str]],
    *,
    actor: str,
    note_key: bytes | None = None,
) -> Submission:
    """Choose one visible edition for the same family, language, format and variant."""
    notes = [(path, text, _note(text, actor, note_key)) for path, text in records]
    current = next((note for path, _, note in notes if path == selected), None)
    if current is None:
        raise ValueError("The selected edition is unavailable.")
    chosen = Asset.model_validate(current.get("asset"))
    if not chosen.family:
        raise ValueError("Assign a document family before selecting a preferred edition.")
    files = []
    for path, text, note in notes:
        if note.get("sensitivity") != current.get("sensitivity"):
            continue
        asset = Asset.model_validate(note.get("asset"))
        if (asset.family, asset.variant, asset.media_type) != (
            chosen.family,
            chosen.variant,
            chosen.media_type,
        ):
            continue
        wanted = path == selected
        if wanted != asset.preferred:
            note.set("asset", asset.model_copy(update={"preferred": wanted}).model_dump())
            rendered = note.render()
            if is_encrypted(Note.parse(text)):
                assert note_key is not None
                rendered = encrypt_note(rendered, note_key)
            files.append(FileChange(path, text, rendered))
    if not files:
        return Submission()
    details: dict[str, Any] = {"type": "document", "field": "asset"}
    return unit.submit(
        registry["document"],
        registry=registry,
        op="update_field",
        by=actor,
        files=files,
        note_id=current.get("id"),
        details=details,
        summary="Choose preferred document edition",
    )
