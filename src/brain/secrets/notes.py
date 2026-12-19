"""Ciphertext-only note bodies, with authenticated routing metadata."""

import base64
import json

from cryptography.exceptions import InvalidTag

from brain.kernel.notes.ids import is_valid_id
from brain.kernel.notes.note import Note
from brain.secrets.store import SecretStoreError, _open, _seal

MARKER = "BRAIN-ENCRYPTED-V1\n"
ROUTING_FIELDS = ("id", "type", "title", "sensitivity", "encrypted", "use_limits")


def is_encrypted(note: Note) -> bool:
    return note.body.startswith(MARKER) or (
        note.frontmatter_error is None and note.get("encrypted") is True
    )


def _aad(note: Note) -> bytes:
    header = note.bom + note.opening + note.frontmatter_text + note.closing
    return b"brain:encrypted-note:v1\x00" + header.encode("utf-8")


def encrypt_note(text: str, key: bytes) -> str:
    fields = Note.parse(text).fields()
    stub = Note.parse("")
    for name in ROUTING_FIELDS:
        if name in fields:
            stub.set(name, fields[name])
    packet = _seal(key, text.encode("utf-8"), _aad(stub))
    return stub.render() + MARKER + json.dumps(packet, separators=(",", ":")) + "\n"


def _packet(stub: Note) -> dict[str, str]:
    if not stub.body.startswith(MARKER) or stub.get("encrypted") is not True:
        raise ValueError("missing encrypted note frame")
    data = json.loads(stub.body.removeprefix(MARKER))
    if not isinstance(data, dict) or data.keys() != {"nonce", "ciphertext"}:
        raise ValueError("invalid encrypted note packet")
    for name in ("nonce", "ciphertext"):
        if not isinstance(data[name], str):
            raise ValueError("invalid encrypted note packet field")
    return {"nonce": data["nonce"], "ciphertext": data["ciphertext"]}


def valid_frame(stub: Note) -> bool:
    try:
        packet = _packet(stub)
        return (
            set(stub.fields()) <= set(ROUTING_FIELDS)
            and is_valid_id(stub.get("id"))
            and isinstance(stub.get("type"), str)
            and stub.get("sensitivity") == "confidential"
            and len(base64.b64decode(packet["nonce"], validate=True)) == 12
            and len(base64.b64decode(packet["ciphertext"], validate=True)) >= 16
        )
    except (ValueError, TypeError):
        return False


def decrypt_note(stub: Note, key: bytes) -> Note:
    try:
        text = _open(key, _packet(stub), _aad(stub)).decode("utf-8")
    except (InvalidTag, ValueError, TypeError):
        raise SecretStoreError("The encrypted note could not be authenticated.") from None
    return Note.parse(text)
