"""The index schema, file location, report type and capability checks."""

from __future__ import annotations

import contextlib
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from brain.kernel.io import fileio

INDEX_FILE = "_brain/index/brain.sqlite"

SCHEMA_VERSION = "4"
SECRET_METADATA = frozenset(
    {
        "id",
        "type",
        "title",
        "sensitivity",
        "service",
        "username_hint",
        "url",
        "last_changed",
        "used_by",
        "use_limits",
    }
)
MENTIONS = "mentions"  # a [[link]] in the body
PROPERTY = "property"  # a [[link]] in a property that isn't a declared relation

_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE files (
    path TEXT PRIMARY KEY, is_note INTEGER NOT NULL, size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL, sha256 TEXT NOT NULL
);
CREATE TABLE notes (
    path TEXT PRIMARY KEY, id TEXT, type TEXT, title TEXT NOT NULL, layer TEXT,
    sensitivity TEXT NOT NULL, status TEXT, created TEXT, updated TEXT,
    valid_from TEXT, valid_to TEXT, frontmatter TEXT NOT NULL, problem TEXT,
    words INTEGER NOT NULL
);
CREATE INDEX notes_id ON notes(id);
CREATE INDEX notes_type ON notes(type);
CREATE TABLE tags (path TEXT NOT NULL, tag TEXT NOT NULL, PRIMARY KEY (path, tag));
CREATE TABLE aliases (path TEXT NOT NULL, alias TEXT NOT NULL, PRIMARY KEY (path, alias));
CREATE TABLE links (
    src TEXT NOT NULL, seq INTEGER NOT NULL, target TEXT NOT NULL, heading TEXT,
    kind TEXT NOT NULL, field TEXT, relation TEXT NOT NULL, line INTEGER, embed INTEGER NOT NULL,
    dst TEXT, status TEXT NOT NULL DEFAULT 'missing', candidates TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (src, seq)
);
CREATE INDEX links_dst ON links(dst);
CREATE VIRTUAL TABLE notes_fts USING fts5(
    path UNINDEXED, title, aliases, tags, body,
    tokenize = 'unicode61 remove_diacritics 2'
);
"""
TABLES = ("meta", "files", "notes", "tags", "aliases", "links")


class IndexUnavailableError(RuntimeError):
    """The index can't be built here (for example, SQLite without FTS5)."""


@dataclass
class RefreshReport:
    rebuilt: bool = False
    added: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    unchanged: int = 0

    @property
    def touched(self) -> bool:
        return bool(self.added or self.changed or self.removed or self.rebuilt)


def fts5_available() -> bool:
    try:
        with contextlib.closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
    except sqlite3.OperationalError:
        return False
    return True


def index_path(root: Path) -> Path:
    return fileio.vault_path(root, INDEX_FILE)


# ------------------------------------------------------------------------------- extraction
