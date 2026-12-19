"""One local approval and one audited outcome for each secret request."""

import datetime as dt
import json
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

from brain.index.store import Index
from brain.kernel.blocks.digest import sha256_text
from brain.kernel.context import Consent
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.kernel.types import Registry
from brain.read.reader import ReadResult, read_note
from brain.secrets import store, window
from brain.secrets.session_access import UNLOCK_SECONDS

AUDIT = "_brain/secrets/reveals.jsonl"


def _display(text: str) -> str:
    return "".join(char if char.isprintable() else f"\\u{ord(char):04x}" for char in text)


def credential_prompt(
    title: str, actor: str, purpose: str, *, consent: Consent | None, confidential: bool = False
) -> str | None:
    if consent is None or consent.actor != actor:
        raise store.SecretStoreError("Confirm this encrypted-data access in chat first.")
    notice = {
        "title": _display(title),
        "actor": _display(actor),
        "purpose": _display(purpose),
        "confidential": confidential,
        "minutes": UNLOCK_SECONDS // 60,
    }
    return window.ask(notice, timeout=120)


@dataclass(frozen=True)
class _Request:
    root: Path
    client: str
    purpose_hash: str
    id: str

    def log(self, outcome: str, note_id: str | None = None) -> None:
        entry = {
            "id": self.id,
            "at": dt.datetime.now(dt.UTC).isoformat(),
            "client": self.client,
            "purpose_sha256": self.purpose_hash,
            "note_id": note_id,
            "outcome": outcome,
        }
        with vault_lock(self.root, by="engine:secret-audit"):
            path = fileio.vault_path(self.root, AUDIT)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(entry) + "\n")
                handle.flush()
                os.fsync(handle.fileno())


def _target(index: Index, registry: Registry, ref: str, purpose: str) -> ReadResult:
    result = read_note(index, registry, ref, purpose=purpose)
    if not result.ok or result.type != "secret" or result.id is None:
        raise store.SecretStoreError("No secret metadata record is available for this purpose.")
    return result


def request_value(
    index: Index, registry: Registry, ref: str, *, actor: str, purpose: str, consent: Consent | None
) -> str:
    root = index.root
    request = _Request(root, actor, sha256_text(purpose), uuid.uuid4().hex)
    request.log("requested")
    outcome = "refused"
    note_id = None
    try:
        if not purpose.strip() or len(purpose) > 600 or not all(c.isprintable() for c in purpose):
            raise store.SecretStoreError("Supply a brief, single-line purpose for the request.")
        target = _target(index, registry, ref, purpose)
        assert target.id is not None
        note_id = target.id
        before = store.encrypted_value(root, note_id)
        password = credential_prompt(target.title or note_id, actor, purpose, consent=consent)
        if not password:
            raise store.SecretStoreError("The secret request was declined or cancelled.")
        key = store.authenticate(root, password)
        with vault_lock(root, by="engine:secret-reveal"):
            current = _target(index, registry, note_id, purpose)
            after = store.encrypted_value(root, note_id)
            if current.title != target.title or before != after:
                raise store.SecretStoreError(
                    "The secret changed during approval. Request it again."
                )
            value = store.decrypt_value(note_id, after, key)
            outcome = "approved"
    finally:
        request.log(outcome, note_id)
    return value
