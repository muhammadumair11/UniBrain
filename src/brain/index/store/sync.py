"""Bring the index up to date with the vault, incrementally or by a full rebuild."""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import tempfile
from pathlib import Path

from brain.index.store.extract import (
    _extract,
    _Extracted,
)
from brain.index.store.schema import (
    _SCHEMA,
    SCHEMA_VERSION,
    IndexUnavailableError,
    RefreshReport,
    fts5_available,
    index_path,
)
from brain.kernel.blocks.digest import sha256_bytes
from brain.kernel.io.fileio import replace_atomic
from brain.kernel.io.lock import vault_lock
from brain.kernel.notes.catalog import Catalog, Entry, ResolutionStatus, is_note_path, vault_files
from brain.kernel.types import Registry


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
        sha = sha256_bytes(raw)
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
        replace_atomic(temp_name, target)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    for name in (target.name + "-journal", target.name + "-wal", target.name + "-shm"):
        with contextlib.suppress(FileNotFoundError):
            (target.parent / name).unlink()
    return report
