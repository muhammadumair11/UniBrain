"""`context`: the notes an AI should see for a question, each with the reason it was chosen.

How a bundle is made:

1. **Purpose first.** Every call states what the context is for. Notes whose ``use_limits``
   say ``not_for`` that purpose are left out entirely: not shown, not walked through, only
   counted. Withheld records can appear as direct title matches, never as graph hops.
2. **Seeds.** Named notes and the strongest keyword and meaning matches for the question.
3. **Walk.** Personalised PageRank from the seeds over the notes within ``max_hops`` links,
   including bounded meaning links, weighted by the rulebook. Activation from several
   seeds adds up; every hop weakens it.
4. **Recency.** Recently updated notes get a small, power-law lift.
5. **Bundle.** Notes best first, while each is worth at least ``min_share`` of the best and the
   token budget lasts. Each carries the strongest path from a seed (``why``) and, if the
   session may see it (the same visibility rule as `read`), the start of its text. Notes that
   didn't fit are listed by title under ``more``, so the AI can `read` them.

The same question on the same vault and rulebook always gives the same bundle: every
loop runs in a fixed order, scores are rounded, and ties are broken by path. The engine calls
no AI; the AI writes any summary itself.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import heapq
import json
import math
import sqlite3
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from brain.agency import dial as dial_settings
from brain.core import fileio
from brain.core.note import Note
from brain.core.types import Registry
from brain.core.validate import Issue, Severity
from brain.index import rulebook as rules
from brain.index.store import catalog_from_index, open_index
from brain.meaning import store as meaning_store
from brain.meaning.embed import STOPWORDS
from brain.read.find import search_rows, words_of
from brain.read.purpose import denied as forbidden_for
from brain.read.visibility import LOCKED, Access, Visibility, visibility, withheld_reason
from brain.secrets.notes import decrypt_note, is_encrypted
from brain.secrets.store import SecretStoreError
from brain.write.edit import locate

CHARS_PER_TOKEN = 4  # a rough, model-independent estimate; budgets are guidance, not limits
ITEM_OVERHEAD = 40  # tokens for an item's title, path and reason
MORE_LIMIT = 20
GOAL_SEED_MIN_SIMILARITY = 0.5
GOAL_SEED_RELATIVE_SIMILARITY = 0.75
GOAL_HOP_MIN_SIMILARITY = 0.65


@dataclass(frozen=True)
class Step:
    """One link on the path from a seed: from `source` along `relation` to `target`."""

    source: str
    relation: str
    direction: str  # "forward" (the source links to the target) or "backward"
    target: str
    similarity: float | None = None  # cosine for an inferred meaning link
    source_path: str | None = None  # exact citation when titles are shared
    target_path: str | None = None


@dataclass
class ContextItem:
    path: str
    id: str | None
    title: str
    type: str | None
    score: float
    seed: str | None  # why it is a starting note: "named" or "keywords: …"; None if reached
    why: list[Step] = field(default_factory=list)
    excerpt: str | None = None
    withheld: str | None = None
    tokens: int = 0
    goal_evidence: GoalEvidence | None = None


@dataclass
class GoalEvidence:
    """The independent route from the goal side, if reached."""

    from_current: bool
    from_goal: bool
    seed: str | None
    why: list[Step]


@dataclass
class GoalContext:
    """The owner-supplied conditions for a goal-directed context bundle."""

    current_state: str
    goal: str
    constraints: str
    shared_evidence: bool = False


@dataclass
class ContextBundle:
    ok: bool
    purpose: str = ""
    query: str = ""
    rulebook: str = ""  # "0.5 (literature)"
    items: list[ContextItem] = field(default_factory=list)
    more: list[dict[str, str]] = field(default_factory=list)
    excluded_by_use_limits: int = 0
    considered: int = 0
    budget: int = 0
    used: int = 0
    issues: list[Issue] = field(default_factory=list)
    meaning_backend: str | None = None
    goal_context: GoalContext | None = None


def _issue(code: str, message: str, fix: str, severity: Severity = Severity.ERROR) -> Issue:
    return Issue(severity, code, None, message, fix)


# ------------------------------------------------------------------------------- use limits


@dataclass
class _Graph:
    out: dict[str, dict[str, float]]  # node -> neighbour -> summed weight
    steps: dict[tuple[str, str], tuple[str, str]]  # (u, v) -> (relation, direction) of best link
    similarities: dict[tuple[str, str], float] = field(default_factory=dict)


def _graph(db: sqlite3.Connection, readable: set[str], book: rules.Rulebook) -> _Graph:
    out: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    best: dict[tuple[str, str], tuple[float, str, str]] = {}
    rows = db.execute(
        "SELECT src, dst, relation FROM links WHERE status = 'resolved' AND dst IS NOT NULL"
        " AND src != dst ORDER BY src, seq"
    )
    for src, dst, relation in rows:
        if src not in readable or dst not in readable:
            continue
        for u, v, forward in ((src, dst, True), (dst, src, False)):
            weight = book.weight(relation, forward=forward)
            if weight <= 0:
                continue
            out[u][v] += weight
            previous = best.get((u, v))
            if previous is None or weight > previous[0]:
                best[(u, v)] = (weight, relation, "forward" if forward else "backward")
    return _Graph(
        {u: dict(vs) for u, vs in out.items()},
        {pair: (relation, direction) for pair, (_, relation, direction) in best.items()},
    )


def _add_meaning_edges(
    graph: _Graph,
    book: rules.Rulebook,
    vectors: dict[str, list[list[float]]],
    meaning_roots: set[str],
    *,
    min_score: float = 0.5,
) -> None:
    """Derive only from the strongest readable seeds to keep the work bounded."""
    roots = sorted(meaning_roots & vectors.keys())
    if not roots:
        return
    neighbours_by_root = meaning_store.rank_many(
        vectors,
        [vectors[node] for node in roots],
        limit=min(3, book.meaning_hits),
        min_score=max(min_score, book.meaning_min_score),
        exclude=roots,
    )
    for node, neighbours in zip(roots, neighbours_by_root, strict=True):
        edges = graph.out.setdefault(node, {})
        for target, score in neighbours:
            if target in edges:
                continue
            edges[target] = min(0.5, book.meaning_weight * score)
            graph.steps[node, target] = ("meaning", "forward")
            graph.similarities[node, target] = score


def _neighbourhood(graph: _Graph, seeds: dict[str, float], book: rules.Rulebook) -> list[str]:
    reached = set(seeds)
    frontier = sorted(seeds)
    for _ in range(book.max_hops):
        following = []
        for node in frontier:
            for neighbour in sorted(graph.out.get(node, {})):
                if neighbour not in reached:
                    reached.add(neighbour)
                    following.append(neighbour)
        frontier = following
    return sorted(reached)


def _personalised_pagerank(
    graph: _Graph, nodes: list[str], seeds: dict[str, float], book: rules.Rulebook
) -> dict[str, float]:
    inside = set(nodes)
    total = sum(seeds.values())
    reset = {node: seeds.get(node, 0.0) / total for node in nodes}
    edges = {
        u: sorted((v, w) for v, w in graph.out.get(u, {}).items() if v in inside) for u in nodes
    }
    sums = {u: sum(w for _, w in edges[u]) for u in nodes}
    score = dict(reset)
    keep = 1.0 - book.restart
    for _ in range(book.iterations):
        following = {node: book.restart * reset[node] for node in nodes}
        dangling = 0.0
        for u in nodes:
            if sums[u] <= 0:
                dangling += score[u]
                continue
            share = keep * score[u] / sums[u]
            for v, w in edges[u]:
                following[v] += share * w
        if dangling:  # a note with no links inside the neighbourhood hands back to the seeds
            for node in nodes:
                following[node] += keep * dangling * reset[node]
        change = sum(abs(following[n] - score[n]) for n in nodes)
        score = following
        if change < book.tolerance:
            break
    return score


def _best_paths(
    graph: _Graph, nodes: list[str], seeds: dict[str, float]
) -> dict[str, list[tuple[str, str]]]:
    """For each note, the most probable path from a seed (Dijkstra on minus log of each step)."""
    inside = set(nodes)
    sums = {u: sum(w for v, w in graph.out.get(u, {}).items() if v in inside) for u in nodes}
    cost = {seed: 0.0 for seed in seeds}
    previous: dict[str, str] = {}
    queue = [(0.0, seed) for seed in sorted(seeds)]
    heapq.heapify(queue)
    done: set[str] = set()
    while queue:
        here_cost, here = heapq.heappop(queue)
        if here in done:
            continue
        done.add(here)
        for there, weight in sorted(graph.out.get(here, {}).items()):
            if there not in inside or there in done or sums[here] <= 0:
                continue
            step = -math.log(weight / sums[here])
            candidate = round(here_cost + step, 12)
            if candidate < cost.get(there, math.inf) or (
                candidate == cost.get(there) and here < previous.get(there, here)
            ):
                cost[there] = candidate
                previous[there] = here
                heapq.heappush(queue, (candidate, there))
    paths: dict[str, list[tuple[str, str]]] = {}
    for node in nodes:
        if node in seeds or node not in previous:
            paths[node] = []
            continue
        chain, cursor = [], node
        while cursor in previous and cursor not in seeds:
            chain.append((previous[cursor], cursor))
            cursor = previous[cursor]
        paths[node] = list(reversed(chain))
    return paths


# --------------------------------------------------------------------------------- recency


def _days_since(value: str | None, now: dt.datetime) -> float | None:
    if not value:
        return None
    try:
        moment = dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=now.tzinfo)
    return max(0.0, (now - moment).total_seconds() / 86400)


USAGE_FILE = "_brain/state/usage.sqlite3"


def _reads(root: Path, book: rules.Rulebook) -> dict[str, str]:
    """When each record was last used (see reason.memory.mark_read); only when activation is on."""
    path = root / USAGE_FILE
    if book.activation_weight <= 0 or not path.is_file():
        return {}
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'reads'").fetchone():
            return {}
        return dict(db.execute("SELECT record, used_on FROM reads"))


def _activation(
    row: sqlite3.Row, reads: dict[str, str], now: dt.datetime, book: rules.Rulebook
) -> float:
    """Notes not touched or used for a long time fade gently; never below 1 - weight."""
    if book.activation_weight <= 0:
        return 1.0
    stamps = [row["updated"], row["created"], reads.get(row["id"] or ""), reads.get(row["path"])]
    ages = [days for stamp in stamps if stamp and (days := _days_since(stamp, now)) is not None]
    if not ages:
        return 1.0
    level: float = 2 ** (-max(0.0, min(ages)) / book.activation_half_life_days)
    return 1.0 - book.activation_weight + book.activation_weight * level


def _recency(row: sqlite3.Row, now: dt.datetime, book: rules.Rulebook) -> float:
    days = _days_since(row["updated"] or row["created"], now)
    if days is None or book.recency_weight == 0:
        return 1.0
    lift: float = (1.0 + days) ** (-book.recency_decay)
    return 1.0 + book.recency_weight * lift


# ----------------------------------------------------------------------------------- bundle


def _excerpt(root: Path, path: str, sha256: str, limit: int, access: Access) -> str:
    text = fileio.read_text(root, path)
    if text is None or hashlib.sha256(text.encode("utf-8")).hexdigest() != sha256:
        return ""
    note = Note.parse(text)
    if is_encrypted(note):
        if access.note_key is None:
            return ""
        try:
            note = decrypt_note(note, access.note_key)
        except SecretStoreError:
            return ""
    body = " ".join(note.body.split())
    if len(body) <= limit:
        return body
    cut = body[:limit].rsplit(" ", 1)[0]
    return cut + " …"


def _tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def context(
    root: Path,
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
    goal_context = None
    if any(value is not None for value in (current_state, goal, constraints)):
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
        goal_context = GoalContext(current_state.strip(), goal.strip(), (constraints or "").strip())
    try:
        # The owner's dial shapes the walk unless the caller passes its own rulebook.
        book = book or dial_settings.apply(rules.load(root), dial_settings.load(root))
    except (rules.RulebookError, dial_settings.DialError) as exc:
        return ContextBundle(
            ok=False,
            issues=[_issue("bad-rulebook", str(exc), "fix _brain/rules/weights.yaml or remove it")],
        )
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
    embedder = (
        meaning_store.refresh(root, registry)
        if meaning
        and (search_texts[0].strip() or seeds)
        and book.meaning_hits
        and book.meaning_weight > 0
        else None
    )
    bundle.meaning_backend = embedder.name if embedder else None
    with open_index(root, registry, refresh_first=embedder is None) as db:
        notes = {
            row["path"]: row
            for row in db.execute(
                "SELECT n.*, f.sha256 FROM notes n JOIN files f ON n.path = f.path ORDER BY n.path"
            )
        }
        allowed = set()
        for path, row in notes.items():
            limits = json.loads(row["frontmatter"]).get("use_limits")
            if forbidden_for(limits, purpose):
                bundle.excluded_by_use_limits += 1
            else:
                allowed.add(path)
        readable = {
            path
            for path in allowed
            if visibility(notes[path]["sensitivity"], access) is Visibility.FULL
        }
        eligible = readable if goal_context else allowed
        keywords = [words_of(text) for text in search_texts]
        if goal_context:
            keywords = [[word for word in terms if word not in STOPWORDS] for terms in keywords]
        starts = [
            _seeds(db, eligible, terms, seeds if index == 0 else (), access, book, bundle)
            for index, terms in enumerate(keywords)
        ]
        graph = _graph(db, readable, book)
    vectors = meaning_store.read_vectors(root, readable, embedder) if embedder else {}
    active_texts = [text for text in search_texts if text.strip()]
    if embedder and vectors and active_texts:
        queries = iter(embedder.embed(active_texts))
        matches = meaning_store.rank_many(
            vectors,
            [[next(queries)] if text.strip() else [] for text in search_texts],
            limit=book.meaning_hits,
            min_score=book.meaning_min_score,
        )
        for index, (start, close) in enumerate(zip(starts, matches, strict=True)):
            if goal_context and index < 2 and close:
                # A weak semantic hit of both anchors would otherwise look like a bridge.
                cutoff = max(GOAL_SEED_MIN_SIMILARITY, close[0][1] * GOAL_SEED_RELATIVE_SIMILARITY)
                close = [(path, score) for path, score in close if score >= cutoff]
            _merge_meaning(start, close, book)

    current = starts[0]
    destination = starts[1] if goal_context else {}
    if not (current or destination):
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
    goal_scores, goal_paths = _walk(graph, destination, book)
    ranking = (
        _goal_ranking(bundle, current_scores, goal_scores, starts[2])
        if goal_context
        else current_scores
    )
    reads = _reads(root, book)
    scored = sorted(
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
            current_paths.get(path, []),
            graph,
            notes,
            access,
            book,
        )
        if goal_context:
            where = destination.get(path)
            goal_why = _steps(goal_paths.get(path, []), graph, notes)
            item.goal_evidence = GoalEvidence(
                path in current_scores, path in goal_scores, where[1] if where else None, goal_why
            )
            item.tokens += _tokens(
                " ".join(f"{s.source} {s.relation} {s.target}" for s in goal_why)
            )
        if bundle.used + item.tokens > limit and bundle.items:
            if len(bundle.more) < MORE_LIMIT:
                bundle.more.append({"path": path, "title": notes[path]["title"]})
            continue
        bundle.items.append(item)
        bundle.used += item.tokens
    if goal_context:
        goal_context.shared_evidence = any(
            evidence.from_current and evidence.from_goal
            for item in bundle.items
            if (evidence := item.goal_evidence) is not None
        )
    return bundle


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
    path_pairs: list[tuple[str, str]],
    graph: _Graph,
    notes: dict[str, sqlite3.Row],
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
    item.why = _steps(path_pairs, graph, notes)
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
