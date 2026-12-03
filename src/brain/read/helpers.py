"""Rank people using readable evidence and recorded connections."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from brain.core.types import Registry
from brain.index.store import open_index
from brain.meaning.embed import load_model, stem, words
from brain.read.context import ContextBundle, Step, context
from brain.read.purpose import denied
from brain.read.visibility import LOCKED, Access, Visibility, visibility

_GENERIC = {"need", "help", "someone", "can", "could", "person", "good", "know", "want"}
_ATTRIBUTION = {"with_person": 1.0, "about": 0.85, "mention": 0.5, "mentions": 0.5}
_SEMANTIC_ATTRIBUTION = {"about", "with_person"}
_SEMANTIC_MIN_SCORE = 0.45


@dataclass(frozen=True)
class _SemanticEvidence:
    person: str
    path: str
    title: str
    text: str
    weight: float
    why: list[Step]


def candidates(
    root: Path,
    registry: Registry,
    query: str,
    *,
    purpose: str,
    access: Access = LOCKED,
) -> tuple[ContextBundle, list[dict[str, Any]]]:
    """Return at most three candidates, each backed by one to three cited notes."""
    bundle = context(root, registry, query, purpose=purpose, access=access, budget=6000)
    if not bundle.ok:
        return bundle, []
    terms = {stem(word) for word in words(query)} - _GENERIC
    backend, _, model = (bundle.meaning_backend or "").partition(":")
    semantic = backend == "fastembed" and bool(model)
    if not terms and not (semantic and any(c.isalpha() and not c.isascii() for c in query)):
        return bundle, []
    with open_index(root, registry, refresh_first=False) as db:
        people: dict[str, tuple[str, dict[str, Any]]] = {}
        details: dict[str, dict[str, Any]] = {}
        paths = {item.path for item in bundle.items if item.withheld is None}
        for row in db.execute("SELECT path, title, type, frontmatter, sensitivity FROM notes"):
            if row["type"] != "person" and row["path"] not in paths:
                continue
            fields = json.loads(row["frontmatter"])
            if visibility(row["sensitivity"], access) is Visibility.FULL and not denied(
                fields.get("use_limits"), purpose
            ):
                details[row["path"]] = fields
                if row["type"] == "person":
                    people[row["path"]] = (row["title"], fields)
        links = db.execute(
            "SELECT src, dst, relation FROM links WHERE status = 'resolved' AND dst IS NOT NULL"
            " ORDER BY src, dst, relation"
        ).fetchall()

    evidence: dict[str, dict[str, tuple[float, dict[str, Any]]]] = defaultdict(dict)
    items = {item.path: item for item in bundle.items if item.path in details}
    semantic_evidence: list[_SemanticEvidence] = []

    def add(
        person: str,
        path: str,
        title: str,
        text: str,
        score: float,
        why: list[Step],
        *,
        similarity: float | None = None,
    ) -> None:
        if score <= 0:
            return
        previous = evidence[person].get(path)
        if previous is None or score > previous[0]:
            evidence[person][path] = (
                score,
                {
                    "path": path,
                    "title": title,
                    "excerpt": text,
                    "date": details[path].get("date"),
                    "why": why,
                    "match": "semantic" if similarity is not None else "lexical",
                    "similarity": similarity,
                },
            )

    for path, (title, fields) in people.items():
        item = items.get(path)
        for key, weight in (("expertise", 1.7), ("interests", 0.5)):
            values = fields.get(key, [])
            for value in values if isinstance(values, list) else []:
                if not isinstance(value, str):
                    continue
                hits = len(terms.intersection(stem(w) for w in words(value)))
                if hits:
                    add(
                        path,
                        path,
                        title,
                        f"Listed {key}: {value}",
                        hits * weight,
                        item.why if item else [],
                    )
                elif semantic and item and value.strip():
                    semantic_evidence.append(
                        _SemanticEvidence(
                            path, path, title, f"Listed {key}: {value}", weight, item.why
                        )
                    )
        if item and item.excerpt:
            hits = len(terms.intersection(stem(w) for w in words(item.excerpt)))
            if hits:
                add(path, path, title, item.excerpt, hits + 4 * item.score, item.why)

    introductions = []
    for source, target, relation in links:
        if target not in people or source == target:
            continue
        if source in people and relation in {"knows", "introduced_by"}:
            introductions.append((source, target, relation))
        item = items.get(source)
        if source in people or not item or relation not in _ATTRIBUTION:
            continue
        fields = details[source]
        lead = fields.get("statement") or fields.get("summary")
        excerpt = " ".join(part for part in (lead, item.excerpt) if isinstance(part, str))
        hits = len(terms.intersection(stem(w) for w in words(excerpt)))
        semantic_source = semantic and relation in _SEMANTIC_ATTRIBUTION and bool(excerpt.strip())
        if hits or semantic_source:
            step = Step(
                item.title,
                relation,
                "forward",
                people[target][0],
                source_path=source,
                target_path=target,
            )
            # A walk can reach a source from this same person. The citation only needs the
            # source-to-person edge in that case, avoiding a circular explanation.
            why_path = [] if any(hop.source_path == target for hop in item.why) else item.why
            if hits:
                add(
                    target,
                    source,
                    item.title,
                    excerpt,
                    hits * _ATTRIBUTION[relation] + 5 * item.score,
                    [*why_path, step],
                )
            else:
                semantic_evidence.append(
                    _SemanticEvidence(
                        target,
                        source,
                        item.title,
                        excerpt,
                        _ATTRIBUTION[relation],
                        [*why_path, step],
                    )
                )

    if semantic_evidence:
        # Score the actual excerpt a client will cite, not unrelated text elsewhere in the note.
        # Only fully readable sources with explicit attribution or listed expertise are eligible.
        texts = list(dict.fromkeys(entry.text for entry in semantic_evidence))
        query_vector, *vectors = load_model(model).embed([query, *texts])
        similarities = {
            text: round(min(1.0, math.sumprod(query_vector, vector)), 6)
            for text, vector in zip(texts, vectors, strict=True)
        }
        for entry in semantic_evidence:
            similarity = similarities[entry.text]
            if similarity >= _SEMANTIC_MIN_SCORE:
                add(
                    entry.person,
                    entry.path,
                    entry.title,
                    entry.text,
                    entry.weight * similarity,
                    entry.why,
                    similarity=similarity,
                )

    ranked = sorted(
        evidence, key=lambda path: (-max(score for score, _ in evidence[path].values()), path)
    )
    return bundle, [
        {
            "path": path,
            "title": people[path][0],
            "relationship": people[path][1].get("relationship"),
            "evidence": [
                item
                for _, item in sorted(
                    evidence[path].values(), key=lambda pair: (-pair[0], pair[1]["path"])
                )[:3]
            ],
            "connections": [
                {
                    "title": people[other][0],
                    "path": other,
                    "relation": relation,
                    "direction": "forward" if left == path else "backward",
                }
                for left, right, relation in introductions
                if path in (left, right)
                for other in (right if left == path else left,)
            ],
        }
        for path in ranked[:3]
    ]
