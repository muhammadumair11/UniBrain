"""Seeds, goal evidence, meaning merges and the items and steps of a bundle."""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path

from brain.index import rulebook as rules
from brain.index.store import catalog_from_index
from brain.kernel.access.visibility import Access, Visibility, visibility, withheld_reason
from brain.kernel.validation import Severity
from brain.read.context.graph import (
    _best_paths,
    _Graph,
    _neighbourhood,
    _personalised_pagerank,
)
from brain.read.context.models import (
    ITEM_OVERHEAD,
    ContextBundle,
    ContextItem,
    Step,
    _issue,
)
from brain.read.context.scoring import (
    _excerpt,
    _tokens,
)
from brain.read.find import search_rows
from brain.write.edit import locate


def _merge_meaning(
    start: dict[str, tuple[float, str]], close: list[tuple[str, float]], book: rules.Rulebook
) -> None:
    best = max((score for _, score in close), default=0.0)
    for path, score in close:
        if score <= 0:
            continue
        weight = book.meaning_weight * score / best
        label = f"meaning: {score:.2f}"
        previous = start.get(path)
        start[path] = (
            (previous[0] + weight, previous[1] + "; " + label) if previous else (weight, label)
        )


def _walk(
    graph: _Graph, start: dict[str, tuple[float, str]], book: rules.Rulebook
) -> tuple[dict[str, float], dict[str, list[tuple[str, str]]]]:
    if not start:
        return {}, {}
    weights = {path: weight for path, (weight, _) in start.items()}
    nodes = _neighbourhood(graph, weights, book)
    return _personalised_pagerank(graph, nodes, weights, book), _best_paths(graph, nodes, weights)


def _goal_ranking(
    bundle: ContextBundle,
    current: dict[str, float],
    destination: dict[str, float],
    supporting: dict[str, tuple[float, str]],
) -> dict[str, float]:
    current_max = max(current.values(), default=1.0)
    goal_max = max(destination.values(), default=1.0)
    if not current.keys() & destination.keys():
        bundle.issues.append(
            _issue(
                "no-shared-goal-evidence",
                "the bounded walks found no evidence reachable from both anchors",
                "treat the results as evidence for one side only",
                Severity.WARNING,
            )
        )
    support_max = max((weight for weight, _ in supporting.values()), default=1.0)
    ranked = {}
    for path in current.keys() | destination.keys():
        left = current.get(path, 0.0) / current_max
        right = destination.get(path, 0.0) / goal_max
        # Two independent paths are stronger evidence than proximity to one anchor alone.
        # Supplementary matches raise relevance slightly without treating constraints as facts.
        relevance = 1.0 + math.sqrt(left * right) if left and right else 0.25 * (left + right)
        support = supporting.get(path)
        ranked[path] = relevance * (1.0 + 0.1 * support[0] / support_max) if support else relevance
    return ranked


def _seeds(
    db: sqlite3.Connection,
    allowed: set[str],
    words: list[str],
    named: tuple[str, ...],
    access: Access,
    book: rules.Rulebook,
    bundle: ContextBundle,
) -> dict[str, tuple[float, str]]:
    found: dict[str, tuple[float, str]] = {}
    if named:
        catalog = catalog_from_index(db)
        for ref in named:
            path, problem = locate(catalog, ref)
            if path is None:
                assert problem is not None
                bundle.issues.append(problem)
            elif path in allowed:
                found[path] = (book.named_weight, "named")
    if words and book.keyword_hits:
        for joiner in ("AND", "OR"):
            rows = [
                r for r in search_rows(db, words, joiner, "", [], access) if r["path"] in allowed
            ]
            if rows:
                break
        rows = rows[: book.keyword_hits]
        strengths = [-float(r["score"]) for r in rows]
        best = max(strengths, default=0.0)
        for row, strength in zip(rows, strengths, strict=True):
            weight = strength / best if best > 0 else 1.0
            label = "keywords: " + ", ".join(words)
            previous = found.get(row["path"])
            found[row["path"]] = (
                (previous[0] + weight, previous[1] + "; " + label) if previous else (weight, label)
            )
    return found


def _item(
    root: Path,
    row: sqlite3.Row,
    score: float,
    seed: tuple[float, str] | None,
    why: list[Step],
    access: Access,
    book: rules.Rulebook,
) -> ContextItem:
    level = visibility(row["sensitivity"], access)
    item = ContextItem(
        path=row["path"],
        id=row["id"],
        title=row["title"],
        type=row["type"],
        score=score,
        seed=seed[1] if seed else None,
        withheld=withheld_reason(level),
    )
    item.why = why
    if level is Visibility.FULL and book.excerpt_chars:
        item.excerpt = (
            _excerpt(root, row["path"], row["sha256"], book.excerpt_chars, access) or None
        )
    words = " ".join(
        [item.title, item.excerpt or "", *(f"{s.source} {s.relation} {s.target}" for s in item.why)]
    )
    item.tokens = ITEM_OVERHEAD + _tokens(words)
    return item


def _steps(
    pairs: list[tuple[str, str]], graph: _Graph, notes: dict[str, sqlite3.Row]
) -> list[Step]:
    return [
        Step(
            notes[source]["title"],
            *graph.steps[source, target],
            notes[target]["title"],
            graph.similarities.get((source, target)),
            source,
            target,
        )
        for source, target in pairs
    ]
