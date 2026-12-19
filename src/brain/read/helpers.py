"""Rank people using readable evidence and recorded connections."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from brain.index.store import Index
from brain.kernel.access.purpose import denied
from brain.kernel.access.visibility import LOCKED, Access, Visibility, visibility
from brain.kernel.types import Registry
from brain.meaning.embed import load_model, stem, words
from brain.read.context import ContextBundle, ContextItem, Step, context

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


@dataclass
class _Ranking:
    """Evidence gathered for each person while ranking candidates."""

    terms: set[str]
    semantic: bool
    people: dict[str, tuple[str, dict[str, Any]]]
    details: dict[str, dict[str, Any]]
    items: dict[str, ContextItem]
    evidence: dict[str, dict[str, tuple[float, dict[str, Any]]]] = field(
        default_factory=lambda: defaultdict(dict)
    )
    semantic_evidence: list[_SemanticEvidence] = field(default_factory=list)

    def add(
        self,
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
        previous = self.evidence[person].get(path)
        if previous is None or score > previous[0]:
            self.evidence[person][path] = (
                score,
                {
                    "path": path,
                    "title": title,
                    "excerpt": text,
                    "date": self.details[path].get("date"),
                    "why": why,
                    "match": "semantic" if similarity is not None else "lexical",
                    "similarity": similarity,
                },
            )

    def listed(self) -> None:
        """Collect evidence from each person's listed expertise, interests and excerpt."""
        for path, (title, fields) in self.people.items():
            item = self.items.get(path)
            for key, weight in (("expertise", 1.7), ("interests", 0.5)):
                values = fields.get(key, [])
                for value in values if isinstance(values, list) else []:
                    if not isinstance(value, str):
                        continue
                    hits = len(self.terms.intersection(stem(w) for w in words(value)))
                    if hits:
                        self.add(
                            path,
                            path,
                            title,
                            f"Listed {key}: {value}",
                            hits * weight,
                            item.why if item else [],
                        )
                    elif self.semantic and item and value.strip():
                        self.semantic_evidence.append(
                            _SemanticEvidence(
                                path, path, title, f"Listed {key}: {value}", weight, item.why
                            )
                        )
            if item and item.excerpt:
                hits = len(self.terms.intersection(stem(w) for w in words(item.excerpt)))
                if hits:
                    self.add(path, path, title, item.excerpt, hits + 4 * item.score, item.why)

    def linked(self, links: list[Any]) -> list[tuple[str, str, str]]:
        """Collect evidence from notes attributed to people; return the introductions."""
        introductions = []
        for source, target, relation in links:
            if target not in self.people or source == target:
                continue
            if source in self.people and relation in {"knows", "introduced_by"}:
                introductions.append((source, target, relation))
            item = self.items.get(source)
            if source in self.people or not item or relation not in _ATTRIBUTION:
                continue
            self._attributed(source, target, relation, item)
        return introductions

    def _attributed(self, source: str, target: str, relation: str, item: ContextItem) -> None:
        fields = self.details[source]
        lead = fields.get("statement") or fields.get("summary")
        excerpt = " ".join(part for part in (lead, item.excerpt) if isinstance(part, str))
        hits = len(self.terms.intersection(stem(w) for w in words(excerpt)))
        semantic_source = (
            self.semantic and relation in _SEMANTIC_ATTRIBUTION and bool(excerpt.strip())
        )
        if not (hits or semantic_source):
            return
        step = Step(
            item.title,
            relation,
            "forward",
            self.people[target][0],
            source_path=source,
            target_path=target,
        )
        # A walk can reach a source from this same person. The citation only needs the
        # source-to-person edge in that case, avoiding a circular explanation.
        why_path = [] if any(hop.source_path == target for hop in item.why) else item.why
        if hits:
            self.add(
                target,
                source,
                item.title,
                excerpt,
                hits * _ATTRIBUTION[relation] + 5 * item.score,
                [*why_path, step],
            )
        else:
            self.semantic_evidence.append(
                _SemanticEvidence(
                    target,
                    source,
                    item.title,
                    excerpt,
                    _ATTRIBUTION[relation],
                    [*why_path, step],
                )
            )

    def score_semantic(self, query: str, model: str) -> None:
        if not self.semantic_evidence:
            return
        # Score the actual excerpt a client will cite, not unrelated text elsewhere in the note.
        # Only fully readable sources with explicit attribution or listed expertise are eligible.
        texts = list(dict.fromkeys(entry.text for entry in self.semantic_evidence))
        query_vector, *vectors = load_model(model).embed([query, *texts])
        similarities = {
            text: round(min(1.0, math.sumprod(query_vector, vector)), 6)
            for text, vector in zip(texts, vectors, strict=True)
        }
        for entry in self.semantic_evidence:
            similarity = similarities[entry.text]
            if similarity >= _SEMANTIC_MIN_SCORE:
                self.add(
                    entry.person,
                    entry.path,
                    entry.title,
                    entry.text,
                    entry.weight * similarity,
                    entry.why,
                    similarity=similarity,
                )

    def results(self, introductions: list[tuple[str, str, str]]) -> list[dict[str, Any]]:
        evidence, people = self.evidence, self.people
        ranked = sorted(
            evidence, key=lambda path: (-max(score for score, _ in evidence[path].values()), path)
        )
        return [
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


def _readable_notes(
    index: Index, registry: Registry, bundle: ContextBundle, purpose: str, access: Access
) -> tuple[dict[str, tuple[str, dict[str, Any]]], dict[str, dict[str, Any]], list[Any]]:
    """Return readable people, readable note fields and resolved links."""
    with index.connect(registry, refresh_first=False) as db:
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
    return people, details, links


def candidates(
    index: Index,
    registry: Registry,
    query: str,
    *,
    purpose: str,
    access: Access = LOCKED,
) -> tuple[ContextBundle, list[dict[str, Any]]]:
    """Return at most three candidates, each backed by one to three cited notes."""
    bundle = context(index, registry, query, purpose=purpose, access=access, budget=6000)
    if not bundle.ok:
        return bundle, []
    terms = {stem(word) for word in words(query)} - _GENERIC
    model = (bundle.meaning_backend or "").partition(":")[2]
    semantic = bool(model)
    if not terms and not (semantic and any(c.isalpha() and not c.isascii() for c in query)):
        return bundle, []
    people, details, links = _readable_notes(index, registry, bundle, purpose, access)
    items = {item.path: item for item in bundle.items if item.path in details}
    ranking = _Ranking(terms, semantic, people, details, items)
    ranking.listed()
    introductions = ranking.linked(links)
    ranking.score_semantic(query, model)
    return bundle, ranking.results(introductions)
