"""Recency, recent-read activation, token estimates and visible excerpts."""

from __future__ import annotations

import datetime as dt
import math
import sqlite3
from contextlib import closing
from pathlib import Path

from brain.index import rulebook as rules
from brain.kernel.access.visibility import Access
from brain.kernel.blocks.digest import sha256_text
from brain.kernel.io import fileio
from brain.kernel.notes.note import Note
from brain.read.context.models import (
    CHARS_PER_TOKEN,
)
from brain.secrets.notes import decrypt_note, is_encrypted
from brain.secrets.store import SecretStoreError


def _days_since(value: str | None, now: dt.datetime) -> float | None:
    if not value:
        return None
    try:
        moment = dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=now.tzinfo)
    return max(0.0, (now - moment).total_seconds() / 86400)


USAGE_FILE = "_brain/state/usage.sqlite3"


def _reads(root: Path, book: rules.Rulebook) -> dict[str, str]:
    """When each record was last used (see reason.memory.mark_read); only when activation is on."""
    path = root / USAGE_FILE
    if book.activation_weight <= 0 or not path.is_file():
        return {}
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'reads'").fetchone():
            return {}
        return dict(db.execute("SELECT record, used_on FROM reads"))


def _activation(
    row: sqlite3.Row, reads: dict[str, str], now: dt.datetime, book: rules.Rulebook
) -> float:
    """Notes not touched or used for a long time fade gently; never below 1 - weight."""
    if book.activation_weight <= 0:
        return 1.0
    stamps = [row["updated"], row["created"], reads.get(row["id"] or ""), reads.get(row["path"])]
    ages = [days for stamp in stamps if stamp and (days := _days_since(stamp, now)) is not None]
    if not ages:
        return 1.0
    level: float = 2 ** (-max(0.0, min(ages)) / book.activation_half_life_days)
    return 1.0 - book.activation_weight + book.activation_weight * level


def _recency(row: sqlite3.Row, now: dt.datetime, book: rules.Rulebook) -> float:
    days = _days_since(row["updated"] or row["created"], now)
    if days is None or book.recency_weight == 0:
        return 1.0
    lift: float = (1.0 + days) ** (-book.recency_decay)
    return 1.0 + book.recency_weight * lift


# ----------------------------------------------------------------------------------- bundle


def _excerpt(root: Path, path: str, sha256: str, limit: int, access: Access) -> str:
    text = fileio.read_text(root, path)
    if text is None or sha256_text(text) != sha256:
        return ""
    note = Note.parse(text)
    if is_encrypted(note):
        if access.note_key is None:
            return ""
        try:
            note = decrypt_note(note, access.note_key)
        except SecretStoreError:
            return ""
    body = " ".join(note.body.split())
    if len(body) <= limit:
        return body
    cut = body[:limit].rsplit(" ", 1)[0]
    return cut + " …"


def _tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)
