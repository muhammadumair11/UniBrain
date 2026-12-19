"""`find`: keyword and property search over the index.

* **Keywords** are matched with SQLite FTS5 over title, aliases, tags and text, ignoring case
  and accents, with prefix matching (``optim`` finds "optimisation"). Every word must match; if
  nothing matches all of them, notes matching any word are returned instead, and the result says
  so (``match: any``).
* **Ranking** is BM25 with the title weighted most, then aliases, tags and text. Ties are broken
  by path, and scores are rounded, so the same query on the same vault always gives the same
  order.
* **Filters** narrow by type, status, tag, folder and last update. With no keywords, filtered
  notes are listed newest first.
* **Sensitivity**: locked confidential notes and secret notes match by title only.
  Locked confidential notes cannot be matched by private metadata filters.

The user's words never reach FTS5 as syntax: each word is quoted, so a query can't break or
widen the search.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any

from brain.index.store import Index
from brain.kernel.access.purpose import denied
from brain.kernel.access.visibility import LOCKED, Access, Visibility, visibility
from brain.kernel.types import Registry

MAX_LIMIT = 100
_WORD = re.compile(r"\w+", re.UNICODE)
# BM25 column weights: path (not indexed), title, aliases, tags, body.
_RANK = "round(bm25(notes_fts, 0.0, 10.0, 6.0, 4.0, 1.0), 6)"
_SNIPPET = "snippet(notes_fts, 4, '**', '**', ' … ', 12)"


@dataclass(frozen=True)
class Hit:
    path: str
    id: str | None
    title: str
    type: str | None
    status: str | None
    sensitivity: str
    updated: str | None
    excerpt: str | None
    score: float | None
    withheld: bool = False


@dataclass
class FindResult:
    hits: list[Hit] = field(default_factory=list)
    match: str = "all"  # all | any | filters
    total: int = 0
    truncated: bool = False
    words: list[str] = field(default_factory=list)


def words_of(query: str) -> list[str]:
    seen: list[str] = []
    for word in _WORD.findall(query.casefold()):
        if word not in seen:
            seen.append(word)
    return seen


def _fts(words: list[str], joiner: str, columns: str) -> str:
    terms = f" {joiner} ".join(f'"{w}"*' for w in words)
    return f"{{{columns}}} : ({terms})"


def find(  # noqa: PLR0913
    index: Index,
    registry: Registry,
    query: str = "",
    *,
    types: tuple[str, ...] = (),
    status: str | None = None,
    tag: str | None = None,
    folder: str | None = None,
    updated_since: str | None = None,
    limit: int = 20,
    access: Access = LOCKED,
    purpose: str | None = None,
) -> FindResult:
    limit = max(1, min(limit, MAX_LIMIT))
    words = words_of(query)
    where, params = _filters(types, status, tag, folder, updated_since)
    if not access.confidential and any(v is not None for v in (status, tag, folder, updated_since)):
        where += " AND n.sensitivity != 'confidential'"
    with index.connect(registry) as db:
        if not words:
            rows = db.execute(
                "SELECT n.*, NULL AS score, NULL AS excerpt FROM notes n"
                f" WHERE 1=1{where} ORDER BY"
                " CASE WHEN n.sensitivity = 'confidential' AND ? = 0 THEN ''"
                " ELSE coalesce(n.updated, '') END DESC, n.path",
                [*params, access.confidential],
            ).fetchall()
            return _result(_allowed(rows, purpose), "filters", limit, words, access)
        for mode, joiner in (("all", "AND"), ("any", "OR")):
            rows = _allowed(search_rows(db, words, joiner, where, params, access), purpose)
            if rows or len(words) == 1:
                excerpts = _snippets(db, rows[:limit], words, joiner, access)
                return _result(rows, mode, limit, words, access, excerpts)
    return FindResult(match="any", words=words)  # pragma: no cover - loop always returns


def _allowed(rows: list[sqlite3.Row], purpose: str | None) -> list[sqlite3.Row]:
    return [
        row for row in rows if not denied(json.loads(row["frontmatter"]).get("use_limits"), purpose)
    ]


def _filters(
    types: tuple[str, ...],
    status: str | None,
    tag: str | None,
    folder: str | None,
    updated_since: str | None,
) -> tuple[str, list[Any]]:
    where, params = "", []
    if types:
        where += f" AND n.type IN ({', '.join('?' for _ in types)})"
        params += list(types)
    if status is not None:
        where += " AND n.status = ?"
        params.append(status)
    if tag is not None:
        where += " AND EXISTS (SELECT 1 FROM tags t WHERE t.path = n.path AND t.tag = ?)"
        params.append(tag.lstrip("#"))
    if folder is not None:
        where += " AND (n.path LIKE ? ESCAPE '\\')"
        prefix = folder.strip("/").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.append(prefix + "/%")
    if updated_since is not None:
        where += " AND n.updated >= ?"
        params.append(updated_since)
    return where, params


def search_rows(
    db: sqlite3.Connection,
    words: list[str],
    joiner: str,
    where: str,
    params: list[Any],
    access: Access,
) -> list[sqlite3.Row]:
    """Notes whose text may be searched match on every column; the others on titles only."""
    searchable = ["public", "personal"] + (["confidential"] if access.confidential else [])
    marks = ", ".join("?" for _ in searchable)
    sql = (
        f"SELECT n.*, {_RANK} AS score, NULL AS excerpt"
        " FROM notes_fts JOIN notes n ON n.path = notes_fts.path"
        f" WHERE notes_fts MATCH ? AND n.sensitivity {{op}} ({marks}){where}"
    )
    full = _fts(words, joiner, "title aliases tags body")
    titles = _fts(words, joiner, "title")
    rows = db.execute(sql.format(op="IN"), [full, *searchable, *params]).fetchall()
    rows += db.execute(sql.format(op="NOT IN"), [titles, *searchable, *params]).fetchall()
    return sorted(rows, key=lambda r: (r["score"], r["path"]))


def _snippets(
    db: sqlite3.Connection,
    rows: list[sqlite3.Row],
    words: list[str],
    joiner: str,
    access: Access,
) -> dict[str, str]:
    """Build excerpts only for returned, fully visible hits."""
    paths = [
        row["path"] for row in rows if visibility(row["sensitivity"], access) is Visibility.FULL
    ]
    if not paths:
        return {}
    marks = ", ".join("?" for _ in paths)
    sql = (
        f"SELECT path, {_SNIPPET} AS excerpt FROM notes_fts "
        f"WHERE notes_fts MATCH ? AND path IN ({marks})"
    )
    return {
        row["path"]: row["excerpt"]
        for row in db.execute(sql, [_fts(words, joiner, "title aliases tags body"), *paths])
    }


def _result(
    rows: list[sqlite3.Row],
    mode: str,
    limit: int,
    words: list[str],
    access: Access,
    excerpts: dict[str, str] | None = None,
) -> FindResult:
    hits = []
    for row in rows[:limit]:
        level = visibility(row["sensitivity"], access)
        hidden = level is not Visibility.FULL
        hits.append(
            Hit(
                path=row["path"],
                id=row["id"],
                title=row["title"],
                type=row["type"],
                status=None if level is Visibility.TITLE else row["status"],
                sensitivity=row["sensitivity"],
                updated=None if level is Visibility.TITLE else row["updated"],
                excerpt=(
                    None
                    if hidden
                    else _clean(
                        excerpts.get(row["path"]) if excerpts is not None else row["excerpt"]
                    )
                ),
                score=None if level is Visibility.TITLE else row["score"],
                withheld=hidden,
            )
        )
    return FindResult(hits, mode, len(rows), len(rows) > limit, words)


def _clean(excerpt: str | None) -> str | None:
    if not excerpt:
        return None
    return " ".join(excerpt.split())
