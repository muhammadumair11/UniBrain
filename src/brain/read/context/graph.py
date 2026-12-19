"""The note graph a context walks: neighbourhood, personalised PageRank and best paths."""

from __future__ import annotations

import heapq
import math
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field

from brain.index import rulebook as rules
from brain.meaning import store as meaning_store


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
