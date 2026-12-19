"""Open the index for reading through a per-command handle, refreshing it at most once."""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from brain.index.store.schema import (
    TABLES,
    IndexUnavailableError,
    index_path,
)
from brain.index.store.sync import (
    catalog_from_index,
    refresh,
)
from brain.kernel.notes.catalog import Catalog
from brain.kernel.types import Registry


class Index:
    """The vault's index as one command sees it: refreshed at most once, on first use.

    The command pipeline makes one for every call (a nested call gets its own) and the dashboard
    one per request; code outside a command makes its own for each operation. Later reads in the
    same command reuse the first refresh, so they see one consistent index, as before. Domain code
    never makes one: it receives the handle from its caller.
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self.fresh = False
        """Whether this command has already refreshed the index."""

    def ensure_fresh(self, registry: Registry) -> None:
        if not self.fresh:
            refresh(self.root, registry)
            self.fresh = True

    @contextlib.contextmanager
    def connect(
        self, registry: Registry, *, refresh_first: bool = True
    ) -> Iterator[sqlite3.Connection]:
        """A read connection to the index, refreshed first unless the caller says not to."""
        if refresh_first:
            self.ensure_fresh(registry)
        db = sqlite3.connect(f"{index_path(self.root).absolute().as_uri()}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    def catalog(self, registry: Registry | None = None) -> Catalog:
        """The vault's catalog from the index, refreshed incrementally.

        Scanning parses every note's frontmatter; the index only re-reads notes whose size or
        modification time changed, so a write on a large vault stays fast. Falls back to a full
        scan when there is no index yet or it can't be used (no FTS5, unreadable types).
        """
        from brain.kernel.types import TypeRegistryError

        root = self.root
        if not index_path(root).is_file():
            return Catalog.scan(root)  # a new or small vault: scanning is cheap, building is not
        try:
            if registry is None:
                from brain.kernel.types.resolve import load_registry

                registry = load_registry(root)
            with self.connect(registry) as db:
                return catalog_from_index(db)
        except (IndexUnavailableError, TypeRegistryError, sqlite3.Error, OSError):
            return Catalog.scan(root)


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
