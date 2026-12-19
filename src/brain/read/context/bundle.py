"""The ``context`` command: rank, budget and explain the notes for one question."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path

from brain.agency import dial as dial_settings
from brain.index import rulebook as rules
from brain.index.store import Index
from brain.kernel.access.purpose import denied as forbidden_for
from brain.kernel.access.visibility import LOCKED, Access, Visibility, visibility
from brain.kernel.types import Registry
from brain.kernel.validation import Severity
from brain.meaning import store as meaning_store
from brain.meaning.embed import STOPWORDS, Embedder
from brain.read.context.graph import (
    _add_meaning_edges,
    _Graph,
    _graph,
)
from brain.read.context.models import (
    GOAL_HOP_MIN_SIMILARITY,
    GOAL_SEED_MIN_SIMILARITY,
    GOAL_SEED_RELATIVE_SIMILARITY,
    MORE_LIMIT,
    ContextBundle,
    ContextItem,
    GoalContext,
    GoalEvidence,
    _issue,
)
from brain.read.context.scoring import (
    _activation,
    _reads,
    _recency,
    _tokens,
)
from brain.read.context.steps import _goal_ranking, _item, _merge_meaning, _seeds, _steps, _walk
from brain.read.find import words_of


def _goal_context(
    current_state: str | None, goal: str | None, constraints: str | None
) -> GoalContext | ContextBundle | None:
    """Build the goal anchors, or a failed bundle when only part of them is given."""
    if not any(value is not None for value in (current_state, goal, constraints)):
        return None
    if not (current_state and current_state.strip() and goal and goal.strip()):
        return ContextBundle(
            ok=False,
            issues=[
                _issue(
                    "goal-anchors-required",
                    "goal context needs both a current state and a goal",
                    "provide current_state and goal, with constraints if relevant",
                )
            ],
        )
    return GoalContext(current_state.strip(), goal.strip(), (constraints or "").strip())


def _rulebook(root: Path, book: rules.Rulebook | None) -> rules.Rulebook | ContextBundle:
    try:
        # The owner's dial shapes the walk unless the caller passes its own rulebook.
        return book or dial_settings.apply(rules.load(root), dial_settings.load(root))
    except (rules.RulebookError, dial_settings.DialError) as exc:
        return ContextBundle(
            ok=False,
            issues=[_issue("bad-rulebook", str(exc), "fix _brain/rules/weights.yaml or remove it")],
        )


def _embedder(
    index: Index,
    registry: Registry,
    meaning: bool,
    search_texts: list[str],
    seeds: tuple[str, ...],
    book: rules.Rulebook,
) -> Embedder | None:
    return (
        meaning_store.refresh(index, registry)
        if meaning
        and (search_texts[0].strip() or seeds)
        and book.meaning_hits
        and book.meaning_weight > 0
        else None
    )


def _allowed(notes: dict[str, sqlite3.Row], purpose: str, bundle: ContextBundle) -> set[str]:
    allowed = set()
    for path, row in notes.items():
        limits = json.loads(row["frontmatter"]).get("use_limits")
        if forbidden_for(limits, purpose):
            bundle.excluded_by_use_limits += 1
        else:
            allowed.add(path)
    return allowed


def _keywords(search_texts: list[str], goal_context: GoalContext | None) -> list[list[str]]:
    keywords = [words_of(text) for text in search_texts]
    if goal_context:
        keywords = [[word for word in terms if word not in STOPWORDS] for terms in keywords]
    return keywords


def _apply_meaning(
    embedder: Embedder | None,
    vectors: dict[str, list[list[float]]],
    search_texts: list[str],
    starts: list[dict[str, tuple[float, str]]],
    goal_context: GoalContext | None,
    book: rules.Rulebook,
) -> None:
    """Merge semantic matches of each search text into its starting notes."""
    active_texts = [text for text in search_texts if text.strip()]
    if not (embedder and vectors and active_texts):
        return
    queries = iter(embedder.embed(active_texts))
    matches = meaning_store.rank_many(
        vectors,
        [[next(queries)] if text.strip() else [] for text in search_texts],
        limit=book.meaning_hits,
        min_score=book.meaning_min_score,
    )
    for position, (start, close) in enumerate(zip(starts, matches, strict=True)):
        if goal_context and position < 2 and close:
            # A weak semantic hit of both anchors would otherwise look like a bridge.
            cutoff = max(GOAL_SEED_MIN_SIMILARITY, close[0][1] * GOAL_SEED_RELATIVE_SIMILARITY)
            close = [(path, score) for path, score in close if score >= cutoff]
        _merge_meaning(start, close, book)


def _no_seeds(bundle: ContextBundle, goal_context: GoalContext | None) -> ContextBundle:
    if not bundle.issues:
        bundle.issues.append(
            _issue(
                "no-seeds",
                (
                    "nothing in the vault matches either goal anchor"
                    if goal_context
                    else "nothing in the vault matches the question"
                ),
                "use other words, or name a note to start from",
                Severity.WARNING,
            )
        )
    return bundle


def _scored(
    root: Path,
    ranking: dict[str, float],
    notes: dict[str, sqlite3.Row],
    moment: dt.datetime,
    book: rules.Rulebook,
) -> list[tuple[float, str]]:
    reads = _reads(root, book)
    return sorted(
        (
            (
                round(
                    score
                    * _recency(notes[path], moment, book)
                    * _activation(notes[path], reads, moment, book),
                    9,
                ),
                path,
            )
            for path, score in ranking.items()
        ),
        key=lambda pair: (-pair[0], pair[1]),
    )


def _add_goal_evidence(
    item: ContextItem,
    path: str,
    destination: dict[str, tuple[float, str]],
    current_scores: dict[str, float],
    goal_walk: tuple[dict[str, float], dict[str, list[tuple[str, str]]]],
    graph: _Graph,
    notes: dict[str, sqlite3.Row],
) -> None:
    goal_scores, goal_paths = goal_walk
    where = destination.get(path)
    goal_why = _steps(goal_paths.get(path, []), graph, notes)
    item.goal_evidence = GoalEvidence(
        path in current_scores, path in goal_scores, where[1] if where else None, goal_why
    )
    item.tokens += _tokens(" ".join(f"{s.source} {s.relation} {s.target}" for s in goal_why))


def _admit(bundle: ContextBundle, item: ContextItem, row: sqlite3.Row, limit: int) -> None:
    """Add the item within the token budget, or list it under ``more``."""
    if bundle.used + item.tokens > limit and bundle.items:
        if len(bundle.more) < MORE_LIMIT:
            bundle.more.append({"path": row["path"], "title": row["title"]})
        return
    bundle.items.append(item)
    bundle.used += item.tokens


def context(  # noqa: PLR0913
    index: Index,
    registry: Registry,
    query: str = "",
    *,
    purpose: str,
    seeds: tuple[str, ...] = (),
    budget: int | None = None,
    access: Access = LOCKED,
    book: rules.Rulebook | None = None,
    now: dt.datetime | None = None,
    meaning: bool = True,
    current_state: str | None = None,
    goal: str | None = None,
    constraints: str | None = None,
) -> ContextBundle:
    """Retrieve question context or evidence connecting a current state to a goal."""
    root = index.root
    if not purpose or not purpose.strip():
        return ContextBundle(
            ok=False,
            issues=[
                _issue(
                    "purpose-required",
                    "context needs a purpose (I8)",
                    "say what the context is for, for example purpose='plan this week'",
                )
            ],
        )
    goal_context = _goal_context(current_state, goal, constraints)
    if isinstance(goal_context, ContextBundle):
        return goal_context
    loaded = _rulebook(root, book)
    if isinstance(loaded, ContextBundle):
        return loaded
    book = loaded
    moment = (now or dt.datetime.now()).astimezone()
    limit = budget or book.budget_tokens
    bundle = ContextBundle(
        ok=True,
        purpose=purpose.strip(),
        query=query,
        budget=limit,
        rulebook=f"{book.version} ({book.status})",
        goal_context=goal_context,
    )

    search_texts = (
        [
            goal_context.current_state,
            goal_context.goal,
            f"{query} {goal_context.constraints}".strip(),
        ]
        if goal_context
        else [query]
    )
    embedder = _embedder(index, registry, meaning, search_texts, seeds, book)
    bundle.meaning_backend = embedder.name if embedder else None
    with index.connect(registry, refresh_first=embedder is None) as db:
        notes = {
            row["path"]: row
            for row in db.execute(
                "SELECT n.*, f.sha256 FROM notes n JOIN files f ON n.path = f.path ORDER BY n.path"
            )
        }
        allowed = _allowed(notes, purpose, bundle)
        readable = {
            path
            for path in allowed
            if visibility(notes[path]["sensitivity"], access) is Visibility.FULL
        }
        eligible = readable if goal_context else allowed
        starts = [
            _seeds(db, eligible, terms, seeds if position == 0 else (), access, book, bundle)
            for position, terms in enumerate(_keywords(search_texts, goal_context))
        ]
        graph = _graph(db, readable, book)
    vectors = meaning_store.read_vectors(root, readable, embedder) if embedder else {}
    _apply_meaning(embedder, vectors, search_texts, starts, goal_context, book)

    current = starts[0]
    destination = starts[1] if goal_context else {}
    if not (current or destination):
        return _no_seeds(bundle, goal_context)

    meaning_roots = {
        path
        for start in (current, destination)
        for path in sorted(start, key=lambda p: (-start[p][0], p))[: book.meaning_hits]
    }
    _add_meaning_edges(
        graph,
        book,
        vectors,
        meaning_roots,
        min_score=GOAL_HOP_MIN_SIMILARITY if goal_context else 0.5,
    )
    current_scores, current_paths = _walk(graph, current, book)
    goal_walk = _walk(graph, destination, book)
    ranking = (
        _goal_ranking(bundle, current_scores, goal_walk[0], starts[2])
        if goal_context
        else current_scores
    )
    scored = _scored(root, ranking, notes, moment, book)
    bundle.considered = len(scored)
    top = scored[0][0] if scored else 0.0
    for score, path in scored:
        if top <= 0 or score < book.min_share * top:
            break
        item = _item(
            root,
            notes[path],
            score,
            current.get(path),
            _steps(current_paths.get(path, []), graph, notes),
            access,
            book,
        )
        if goal_context:
            _add_goal_evidence(item, path, destination, current_scores, goal_walk, graph, notes)
        _admit(bundle, item, notes[path], limit)
    if goal_context:
        goal_context.shared_evidence = any(
            evidence.from_current and evidence.from_goal
            for item in bundle.items
            if (evidence := item.goal_evidence) is not None
        )
    return bundle
