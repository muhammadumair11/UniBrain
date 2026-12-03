"""The index: a derived SQLite database of notes, links and keywords.

The vault's files are the truth; the index is a fast, disposable view of them, stored in
``_brain/index/brain.sqlite`` (never committed to git). It holds:

* ``files``: every file the engine sees, with size, modification time and SHA-256;
* ``notes``: one row per note: ID, type, title, layer, sensitivity, status, dates, the
  properties as JSON, and any problem reading it;
* ``tags`` and ``aliases``;
* ``links``: every link in a note, from a property (a typed relation when the property is a
  declared relation field) or from the body (``mentions``), with its resolution: the note
  it points to, or ``missing`` / ``ambiguous`` with the candidates (never guessed);
* ``notes_fts``: an FTS5 keyword index over title, aliases, tags and body, accent-insensitive.

**Refreshing** compares each file's size and modification time with the index, hashes only the
files that look different, and re-reads only those whose content really changed. Links are then
re-resolved across the whole vault, because a new or renamed note can change where an existing
link points. A **full rebuild** runs the same steps on an empty database and swaps it in
atomically, so incremental and full results agree by construction, and rebuilding twice gives
the same rows. Nothing in the index depends on the time it was built.

The index never changes a note; it writes only inside ``_brain/index/``. Refreshing holds
the vault write lock, so it never reads a note half-way through an engine write.
"""

from __future__ import annotations

import contextlib
import contextvars
import datetime as dt
import hashlib
import json
import os
import sqlite3
import tempfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brain.core import fileio
from brain.core.catalog import Catalog, Entry, ResolutionStatus, is_note_path, vault_files
from brain.core.ids import is_valid_id
from brain.core.links import Link, body_links, property_links
from brain.core.lock import vault_lock
from brain.core.note import Note
from brain.core.types import Kind, Registry, Sensitivity, TypeDef
from brain.secrets.notes import ROUTING_FIELDS, is_encrypted

INDEX_FILE = "_brain/index/brain.sqlite"
_REFRESHED_IN_COMMAND: contextvars.ContextVar[set[str] | None] = contextvars.ContextVar(
    "brain_index_refreshed_in_command", default=None
)
SCHEMA_VERSION = "3"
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


@dataclass
class _Extracted:
    note: dict[str, Any]
    tags: list[str]
    aliases: list[str]
    links: list[tuple[Any, ...]]
    body: str


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value.isoformat(timespec="minutes")
    if isinstance(value, dt.date):
        return value.isoformat()
    return str(value)


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        items: Iterable[Any] = value.replace(",", " ").split() if value.strip() else []
    elif isinstance(value, list | tuple):
        items = value
    else:
        return []
    return [str(item).strip() for item in items if item is not None and str(item).strip()]


def _aliases(value: Any) -> list[str]:
    """Obsidian aliases: a list, or one alias as text (commas are part of an alias)."""
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list | tuple):
        return sorted(
            {str(item).strip() for item in value if item is not None and str(item).strip()}
        )
    return []


def _sensitivity(fields: dict[str, Any], typedef: TypeDef | None) -> str:
    if fields.get("type") == "secret":
        return Sensitivity.SECRET.value
    value = fields.get("sensitivity")
    allowed = {s.value for s in Sensitivity}
    if isinstance(value, str) and value in allowed:
        return value
    return (typedef.sensitivity_default if typedef else Sensitivity.PERSONAL).value


def _relation_for(link: Link, typedef: TypeDef | None) -> str:
    if link.field is None:
        return MENTIONS
    spec = typedef.fields.get(link.field) if typedef else None
    if spec is not None and spec.kind is Kind.RELATION and spec.relation:
        return spec.relation
    return PROPERTY


def _extract(path: str, raw: bytes, registry: Registry) -> _Extracted:
    stem = path.rsplit("/", 1)[-1][:-3]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        row = _note_row(path, stem, {}, None, "file is not UTF-8 text", "")
        return _Extracted(row, [], [], [], "")
    note = Note.parse(text)
    problem = None if note.frontmatter_error is None else str(note.frontmatter_error)
    fields = {} if problem else note.fields()
    type_name = fields.get("type")
    typedef = registry[type_name] if isinstance(type_name, str) and type_name in registry else None
    body = note.body
    encrypted = is_encrypted(note)
    if encrypted:
        fields = {name: fields[name] for name in ROUTING_FIELDS if name in fields}
        fields.update(encrypted=True, sensitivity="confidential")
        body = ""
        problem = None
    elif _sensitivity(fields, typedef) == Sensitivity.SECRET.value:
        fields = {name: value for name, value in fields.items() if name in SECRET_METADATA}
        fields["sensitivity"] = Sensitivity.SECRET.value
        body = ""
    row = _note_row(path, stem, fields, typedef, problem, body)

    links: list[tuple[Any, ...]] = []
    found = [] if encrypted else [*property_links(fields), *body_links(body)]
    for seq, link in enumerate(found):
        if link.is_self_link:
            continue
        links.append(
            (
                path,
                seq,
                link.target,
                link.heading,
                "body" if link.field is None else "property",
                link.field,
                _relation_for(link, typedef),
                link.line,
                int(link.embed),
            )
        )
    tags = sorted({t.lstrip("#") for t in _strings(fields.get("tags")) if t.lstrip("#")})
    aliases = _aliases(fields.get("aliases"))
    return _Extracted(row, tags, aliases, links, body)


def _note_row(
    path: str,
    stem: str,
    fields: dict[str, Any],
    typedef: TypeDef | None,
    problem: str | None,
    body: str,
) -> dict[str, Any]:
    title = fields.get("title")
    raw_id = fields.get("id")
    raw_type = fields.get("type")
    return {
        "path": path,
        "id": str(raw_id) if is_valid_id(raw_id) else None,
        "type": raw_type if isinstance(raw_type, str) else None,
        "title": title.strip() if isinstance(title, str) and title.strip() else stem,
        "layer": typedef.layer.value if typedef else None,
        "sensitivity": _sensitivity(fields, typedef),
        "status": _text(fields.get("status")),
        "created": _text(fields.get("created")),
        "updated": _text(fields.get("updated")),
        "valid_from": _text(fields.get("valid_from")),
        "valid_to": _text(fields.get("valid_to")),
        "frontmatter": json.dumps(fields, default=_text, ensure_ascii=False, sort_keys=True),
        "problem": problem,
        "words": len(body.split()),
    }


# ------------------------------------------------------------------------------- database


def _connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, isolation_level=None)
    db.execute("PRAGMA foreign_keys = OFF")
    return db


def _create(db: sqlite3.Connection) -> None:
    db.executescript(_SCHEMA)
    db.execute("INSERT INTO meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))


def _usable(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        with contextlib.closing(_connect(path)) as db:
            row = db.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
            db.execute("SELECT count(*) FROM notes_fts").fetchone()
    except sqlite3.DatabaseError:
        return False
    return row is not None and row[0] == SCHEMA_VERSION


def _remove_note(db: sqlite3.Connection, path: str) -> None:
    for table, column in (
        ("notes", "path"),
        ("tags", "path"),
        ("aliases", "path"),
        ("links", "src"),
        ("notes_fts", "path"),
    ):
        db.execute(f"DELETE FROM {table} WHERE {column} = ?", (path,))


def _insert_note(db: sqlite3.Connection, data: _Extracted) -> None:
    row = data.note
    db.execute(
        f"INSERT INTO notes ({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})",
        tuple(row.values()),
    )
    db.executemany("INSERT INTO tags VALUES (?, ?)", [(row["path"], t) for t in data.tags])
    db.executemany("INSERT INTO aliases VALUES (?, ?)", [(row["path"], a) for a in data.aliases])
    db.executemany(
        "INSERT INTO links (src, seq, target, heading, kind, field, relation, line, embed) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        data.links,
    )
    db.execute(
        "INSERT INTO notes_fts (path, title, aliases, tags, body) VALUES (?, ?, ?, ?, ?)",
        (row["path"], row["title"], " ".join(data.aliases), " ".join(data.tags), data.body),
    )


def catalog_from_index(db: sqlite3.Connection) -> Catalog:
    """The catalog as the index knows it: no file is read (fast on large vaults)."""
    notes = {
        path: Entry(path, True, note_id, title, type_name)
        for path, note_id, title, type_name in db.execute("SELECT path, id, title, type FROM notes")
    }
    entries = [
        notes.get(path) or Entry(path, bool(is_note))
        for path, is_note in db.execute("SELECT path, is_note FROM files ORDER BY path")
    ]
    return Catalog(entries)


def _resolve_links(db: sqlite3.Connection) -> None:
    catalog = catalog_from_index(db)
    updates = []
    for src, seq, target in db.execute("SELECT src, seq, target FROM links ORDER BY src, seq"):
        found = catalog.resolve(target, from_path=src)
        status = found.status.value
        dst = found.path if found.status is ResolutionStatus.RESOLVED else None
        candidates = json.dumps(
            list(found.candidates) if found.status is ResolutionStatus.AMBIGUOUS else []
        )
        updates.append((dst, status, candidates, src, seq))
    db.executemany(
        "UPDATE links SET dst = ?, status = ?, candidates = ? WHERE src = ? AND seq = ?", updates
    )


def _sync(db: sqlite3.Connection, root: Path, registry: Registry, report: RefreshReport) -> None:
    known = {
        path: (size, mtime, sha)
        for path, size, mtime, sha in db.execute("SELECT path, size, mtime_ns, sha256 FROM files")
    }
    seen: set[str] = set()
    for absolute, relative in vault_files(root):
        seen.add(relative)
        stat = absolute.stat()
        previous = known.get(relative)
        if previous is not None and previous[:2] == (stat.st_size, stat.st_mtime_ns):
            report.unchanged += 1
            continue
        raw = absolute.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        is_note = is_note_path(relative)
        if previous is not None and previous[2] == sha:  # touched but not changed
            db.execute(
                "UPDATE files SET size = ?, mtime_ns = ? WHERE path = ?",
                (stat.st_size, stat.st_mtime_ns, relative),
            )
            report.unchanged += 1
            continue
        db.execute(
            "INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?, ?)",
            (relative, int(is_note), stat.st_size, stat.st_mtime_ns, sha),
        )
        (report.changed if previous is not None else report.added).append(relative)
        if is_note:
            if previous is not None:
                _remove_note(db, relative)
            _insert_note(db, _extract(relative, raw, registry))
    for relative in sorted(set(known) - seen):
        db.execute("DELETE FROM files WHERE path = ?", (relative,))
        _remove_note(db, relative)
        report.removed.append(relative)
    if report.touched:
        _resolve_links(db)


def refresh(root: Path, registry: Registry, *, full: bool = False) -> RefreshReport:
    """Bring the index up to date with the vault. Rebuilds from scratch if asked, if the index
    is missing or unreadable, or if it was built by a different schema version."""
    if not fts5_available():
        raise IndexUnavailableError(
            "this Python's SQLite has no FTS5 keyword search; install Python with uv "
            "(it includes FTS5) and run the engine with it"
        )
    target = index_path(root)
    with vault_lock(root, by="engine:index"):
        if full or not _usable(target):
            return _rebuild(root, registry, target)
        report = RefreshReport()
        with contextlib.closing(_connect(target)) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                _sync(db, root, registry, report)
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")
        return report


def _rebuild(root: Path, registry: Registry, target: Path) -> RefreshReport:
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=target.parent, prefix=".brain-", suffix=".tmp")
    os.close(handle)
    report = RefreshReport(rebuilt=True)
    try:
        with contextlib.closing(_connect(Path(temp_name))) as db:
            _create(db)  # executescript manages its own transaction
            db.execute("BEGIN")
            _sync(db, root, registry, report)
            db.execute("COMMIT")
        os.replace(temp_name, target)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    for name in (target.name + "-journal", target.name + "-wal", target.name + "-shm"):
        with contextlib.suppress(FileNotFoundError):
            (target.parent / name).unlink()
    return report


@contextlib.contextmanager
def command_scope() -> Iterator[None]:
    """Coalesce redundant read refreshes within one command, never across commands."""
    token = _REFRESHED_IN_COMMAND.set(set())
    try:
        yield
    finally:
        _REFRESHED_IN_COMMAND.reset(token)


def ensure_refreshed(root: Path, registry: Registry) -> None:
    """Refresh at most once per command for this vault."""
    scope = _REFRESHED_IN_COMMAND.get()
    key = os.path.normcase(str(root.resolve()))
    if scope is not None and key in scope:
        return
    refresh(root, registry)
    if scope is not None:
        scope.add(key)


def refreshed_in_scope(root: Path) -> bool:
    """Whether the current command already refreshed this vault's index."""
    scope = _REFRESHED_IN_COMMAND.get()
    return scope is not None and os.path.normcase(str(root.resolve())) in scope


@contextlib.contextmanager
def open_index(
    root: Path, registry: Registry, *, refresh_first: bool = True
) -> Iterator[sqlite3.Connection]:
    """A read connection to an up-to-date index."""
    if refresh_first:
        ensure_refreshed(root, registry)
    db = sqlite3.connect(f"{index_path(root).absolute().as_uri()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        yield db
    finally:
        db.close()


def dump(root: Path) -> list[tuple[Any, ...]]:
    """Every row of every table in a fixed order, for comparing two indexes."""
    rows: list[tuple[Any, ...]] = []
    with contextlib.closing(sqlite3.connect(index_path(root))) as db:
        for table in TABLES:
            for row in sorted(db.execute(f"SELECT * FROM {table}"), key=repr):
                rows.append((table, *row))
        for row in sorted(
            db.execute("SELECT path, title, aliases, tags, body FROM notes_fts"), key=repr
        ):
            rows.append(("notes_fts", *row))
    return rows


def catalog_from_index_path(root: Path) -> Catalog:
    """The catalog read from an existing index without refreshing it."""
    with contextlib.closing(
        sqlite3.connect(f"{index_path(root).absolute().as_uri()}?mode=ro", uri=True)
    ) as db:
        return catalog_from_index(db)


def fast_catalog(root: Path, registry: Registry | None = None) -> Catalog:
    """The vault's catalog from the index, refreshed incrementally.

    Scanning parses every note's frontmatter; the index only re-reads notes whose size or
    modification time changed, so a write on a large vault stays fast. Falls back to a full
    scan when there is no index yet or it can't be used (no FTS5, unreadable types).
    """
    from brain.core.types import TypeRegistryError

    if not index_path(root).is_file():
        return Catalog.scan(root)  # a new or small vault: scanning is cheap, building is not
    try:
        if registry is None:
            from brain.interfaces.registry import load_registry

            registry = load_registry(root)
        with open_index(root, registry) as db:
            return catalog_from_index(db)
    except (IndexUnavailableError, TypeRegistryError, sqlite3.Error, OSError):
        return Catalog.scan(root)
