"""Vectors for every note, kept beside the search index .

Vectors live in `_brain/index/meaning.sqlite`, a derived file like the search index: never
committed, rebuilt from the notes at any time. Only notes whose content changed are embedded
again. Secrets and encrypted notes are never embedded. Results only include notes the
session may read in full, and respect use limits.
"""

from __future__ import annotations

import array
import contextlib
import importlib
import json
import math
import re
import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from brain.index.store import Index
from brain.kernel import settings
from brain.kernel.access.purpose import denied
from brain.kernel.access.visibility import LOCKED, Access, Visibility, visibility
from brain.kernel.io import fileio
from brain.kernel.notes.body import headings
from brain.kernel.notes.note import Note
from brain.kernel.types import Registry
from brain.meaning.embed import Embedder, choose

FILE = "_brain/index/meaning.sqlite"
LAYOUT = "sections-v2"
TEXT_CHARS = 1500
_LINK = re.compile(r"\[\[([^\]|#]*)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")


def _texts(title: str, raw: str) -> list[str]:
    """Index frontmatter evidence and substantive sections."""
    note = Note.parse(raw)
    fields = note.fields()
    lines = note.body.splitlines()
    sections = headings(note.body)
    intro = lines[: sections[0].line] if sections else lines
    parts = [("", "\n".join(intro))]
    for index, section in enumerate(sections):
        end = sections[index + 1].line if index + 1 < len(sections) else len(lines)
        text = "\n".join(lines[section.line + 1 : end]).strip()
        if text:
            parts.append((section.text, text))
    lead = " ".join(
        value
        for key in ("statement", "summary", "did")
        if isinstance(value := fields.get(key), str)
    )
    parts[0] = ("", f"{lead} {parts[0][1]}".strip())
    if fields.get("type") == "person":
        for key in ("expertise", "interests"):
            values = fields.get(key)
            if isinstance(values, list):
                text = ", ".join(value.strip() for value in values if isinstance(value, str))
                if text.strip(", "):
                    parts.append((key, text))
    texts: list[str] = []
    for heading, body in parts:
        cleaned = _LINK.sub(lambda m: m.group(2) or m.group(1), body)
        prefix = f"{title}. {heading} "[: TEXT_CHARS // 3]
        width = TEXT_CHARS - len(prefix)
        texts.extend(prefix + cleaned[i : i + width] for i in range(0, len(cleaned) or 1, width))
    return texts


def _pack(vector: list[float]) -> bytes:
    return array.array("f", vector).tobytes()


def _unpack(blob: bytes) -> list[float]:
    values = array.array("f")
    values.frombytes(blob)
    return values.tolist()


def refresh(index: Index, registry: Registry, embedder: Embedder | None = None) -> Embedder:
    """Bring the vectors up to date with the notes. Returns the embedder used."""
    root = index.root
    embedder = embedder or choose(root)
    with index.connect(registry) as db:
        rows = db.execute(
            "SELECT n.path, n.title, n.type, n.frontmatter, n.sensitivity, f.sha256 "
            "FROM notes n JOIN files f ON n.path = f.path"
        ).fetchall()
    target = fileio.vault_path(root, FILE)
    target.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(target)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
        layout = db.execute("SELECT value FROM meta WHERE key = 'layout'").fetchone()
        if layout != (LAYOUT,):
            db.execute("DROP TABLE IF EXISTS vectors")
            db.execute("INSERT OR REPLACE INTO meta VALUES ('layout', ?)", (LAYOUT,))
        db.execute(
            "CREATE TABLE IF NOT EXISTS vectors (path TEXT, chunk INTEGER, sha256 TEXT, "
            "vector BLOB, PRIMARY KEY (path, chunk))"
        )
        model = db.execute("SELECT value FROM meta WHERE key = 'embedder'").fetchone()
        if model is None or model[0] != embedder.name:
            db.execute("DELETE FROM vectors")
            db.execute("INSERT OR REPLACE INTO meta VALUES ('embedder', ?)", (embedder.name,))
        known = dict(db.execute("SELECT DISTINCT path, sha256 FROM vectors"))
        strict = settings.privacy(root) == "strict"
        wanted: dict[str, tuple[str, str]] = {}
        for row in rows:
            fields = json.loads(row["frontmatter"] or "{}")
            if row["type"] == "secret" or fields.get("encrypted") or row["sensitivity"] == "secret":
                continue
            if strict and row["sensitivity"] in ("confidential", "secret"):
                continue  # strict vaults never embed confidential notes
            wanted[row["path"]] = (row["title"], row["sha256"])
        gone = [path for path in known if path not in wanted]
        todo = sorted(p for p, (_, digest) in wanted.items() if known.get(p) != digest)
        db.executemany("DELETE FROM vectors WHERE path = ?", [(p,) for p in gone + todo])
        entries: list[tuple[str, int, str, str]] = []
        for path in todo:
            raw = fileio.read_text(root, path) or ""
            title, digest = wanted[path]
            entries.extend((path, i, digest, text) for i, text in enumerate(_texts(title, raw)))
        vectors = embedder.embed([text for _, _, _, text in entries]) if entries else []
        for (path, chunk, digest, _), vector in zip(entries, vectors, strict=True):
            db.execute(
                "INSERT INTO vectors VALUES (?, ?, ?, ?)",
                (path, chunk, digest, _pack(vector)),
            )
    return embedder


def read_vectors(root: Path, only: set[str], embedder: Embedder) -> dict[str, list[list[float]]]:
    """Load sections of eligible records in stable order."""
    vectors: dict[str, list[list[float]]] = {}
    with contextlib.closing(sqlite3.connect(fileio.vault_path(root, FILE))) as db:
        for path, blob in db.execute(
            "SELECT path, vector FROM vectors "
            "WHERE (SELECT value FROM meta WHERE key = 'embedder') = ? ORDER BY path, chunk",
            (embedder.name,),
        ):
            if path in only:
                vectors.setdefault(path, []).append(_unpack(blob))
    return vectors


def rank(
    vectors: dict[str, list[list[float]]],
    queries: list[list[float]],
    *,
    limit: int,
    min_score: float,
    exclude: str | None = None,
) -> list[tuple[str, float]]:
    """Rank notes by their best matching section pair, with one result per note."""
    return rank_many(
        vectors,
        [queries],
        limit=limit,
        min_score=min_score,
        exclude=[exclude],
    )[0]


def rank_many(
    vectors: dict[str, list[list[float]]],
    query_groups: list[list[list[float]]],
    *,
    limit: int,
    min_score: float,
    exclude: Sequence[str | None] | None = None,
) -> list[list[tuple[str, float]]]:
    """Rank several query vectors against one section index."""
    excluded: list[str | None] = (
        list(exclude) if exclude is not None else [None] * len(query_groups)
    )
    if len(excluded) != len(query_groups):
        raise ValueError("one excluded path is required for each query group")
    matrix_scores = _matrix_scores(vectors, query_groups, excluded)
    if matrix_scores is None:
        matrix_scores = [
            {
                path: max(math.sumprod(query, section) for query in queries for section in chunks)
                for path, chunks in vectors.items()
                if path != skipped and chunks and queries
            }
            for queries, skipped in zip(query_groups, excluded, strict=True)
        ]
    return [_ranked(scores, limit, min_score) for scores in matrix_scores]


def _ranked(scores: dict[str, float], limit: int, min_score: float) -> list[tuple[str, float]]:
    ranked = [
        (path, round(min(1.0, score), 6))
        for path, score in scores.items()
        if min(1.0, score) >= min_score
    ]
    ranked.sort(key=lambda item: (-item[1], item[0]))
    return ranked[:limit]


def _matrix_scores(
    vectors: dict[str, list[list[float]]],
    query_groups: list[list[list[float]]],
    exclude: list[str | None],
) -> list[dict[str, float]] | None:
    """Use NumPy's vectorized dot product when the optional meaning extra is installed."""
    try:
        np: Any = importlib.import_module("numpy")
    except ImportError:
        return None
    paths: list[str] = []
    sections: list[list[float]] = []
    for path, chunks in vectors.items():
        for chunk in chunks:
            paths.append(path)
            sections.append(chunk)
    ranges: list[tuple[int, int]] = []
    queries: list[list[float]] = []
    for group in query_groups:
        start = len(queries)
        queries.extend(group)
        ranges.append((start, len(queries)))
    if not sections or not queries:
        return [{} for _ in query_groups]
    try:
        matrix = np.asarray(sections, dtype=np.float64)
        query_matrix = np.asarray(queries, dtype=np.float64)
        similarities = matrix @ query_matrix.T
    except (TypeError, ValueError):
        return None
    result: list[dict[str, float]] = []
    for (start, end), skipped in zip(ranges, exclude, strict=True):
        if start == end:
            result.append({})
            continue
        section_scores = similarities[:, start:end].max(axis=1)
        scores: dict[str, float] = {}
        for path, similarity in zip(paths, section_scores, strict=True):
            if path != skipped:
                scores[path] = max(scores.get(path, -math.inf), float(similarity))
        result.append(scores)
    return result


def similar(  # noqa: PLR0913
    index: Index,
    registry: Registry,
    text: str,
    *,
    limit: int = 10,
    access: Access = LOCKED,
    purpose: str | None = None,
    only: set[str] | None = None,
    min_score: float = 0.0,
    embedder: Embedder | None = None,
) -> list[tuple[str, float]]:
    """The notes closest in meaning to `text`, best first, as (path, cosine) pairs."""
    root = index.root
    if not text.strip():
        return []
    embedder = refresh(index, registry, embedder)
    with index.connect(registry, refresh_first=False) as db:
        eligible = {
            row["path"]
            for row in db.execute("SELECT path, sensitivity, frontmatter FROM notes")
            if (only is None or row["path"] in only)
            and visibility(row["sensitivity"], access) is Visibility.FULL
            and (
                not purpose
                or not denied(json.loads(row["frontmatter"] or "{}").get("use_limits"), purpose)
            )
        }
    return rank(
        read_vectors(root, eligible, embedder),
        embedder.embed([text]),
        limit=limit,
        min_score=min_score,
    )
