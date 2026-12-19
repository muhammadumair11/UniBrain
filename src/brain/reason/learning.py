"""Recall, the revisit ladder and deterministic discovery."""

import datetime as dt
from collections import Counter, deque
from pathlib import Path
from typing import Any

from brain.agency.policy import area_keys
from brain.attention.alignment import Hierarchy
from brain.history import authorship
from brain.kernel.blocks.digest import sha256_json
from brain.kernel.io import fileio
from brain.kernel.notes.catalog import Catalog
from brain.kernel.notes.note import Note
from brain.kernel.validation import date_value

DEPTHS = ("L0", "L1", "L2", "L3", "L4")
INTERVALS = (1, 2, 7, 21, 75)


def revisit_fields(depth: str, on: dt.date) -> dict[str, str]:
    return {
        "depth": depth,
        "last_touched": on.isoformat(),
        "next_revisit": (on + dt.timedelta(days=INTERVALS[DEPTHS.index(depth)])).isoformat(),
    }


def due(graph: Hierarchy, on: dt.date) -> list[dict[str, Any]]:
    items = []
    for path, fields in graph.records.items():
        date = date_value(fields.get("next_revisit"))
        if date is not None and date <= on and fields["status"] != "archived":
            items.append(
                {
                    "path": path,
                    "id": fields["id"],
                    "title": fields["title"],
                    "depth": fields.get("depth"),
                    "due_on": date.isoformat(),
                }
            )
    return sorted(items, key=lambda item: (item["due_on"], item["path"]))


def authorship_report(
    root: Path, graph: Hierarchy, *, start: dt.date | None, end: dt.date | None
) -> dict[str, Any]:
    catalog = Catalog.scan(root)
    ledger = authorship.recorded(root)
    totals: Counter[str] = Counter()
    by_area: dict[str, Counter[str]] = {}
    by_month: dict[str, Counter[str]] = {}
    for path, fields in graph.records.items():
        raw = fileio.read_text(root, path)
        if raw is None:
            continue
        groups = area_keys(root, catalog, fields, path) or {"unassigned"}
        for entry in authorship.current(Note.parse(raw).body, ledger.get(path, {})):
            if (start and (entry.day is None or entry.day < start)) or (
                end and (entry.day is None or entry.day > end)
            ):
                continue
            actor = (
                "owner"
                if entry.actor in {"owner", "owner:obsidian"}
                else "ai"
                if entry.actor.startswith("ai:")
                else "unknown"
            )
            totals[actor] += 1
            month = entry.day.strftime("%Y-%m") if entry.day else "unknown"
            by_month.setdefault(month, Counter())[actor] += 1
            for area in groups:
                by_area.setdefault(area, Counter())[actor] += 1
    return {"sections": totals, "by_area": by_area, "by_month": by_month}


def _neighbours(graph: Hierarchy) -> dict[str, set[str]]:
    neighbours: dict[str, set[str]] = {}
    for (source, _), targets in graph.edges.items():
        for target in targets - {source}:
            neighbours.setdefault(source, set()).add(target)
            neighbours.setdefault(target, set()).add(source)
    return neighbours


def _labels(nodes: list[str], neighbours: dict[str, set[str]]) -> dict[str, str]:
    labels = dict(zip(nodes, nodes, strict=True))
    for _ in range(20):
        prior = labels.copy()
        for node in nodes:
            counts = Counter(labels[other] for other in neighbours[node])
            best = max(counts.values())
            if counts[labels[node]] < best:
                labels[node] = min(label for label, count in counts.items() if count == best)
        if labels == prior:
            break
    return labels


def _dependence(start: str, neighbours: dict[str, set[str]]) -> tuple[list[str], dict[str, float]]:
    """Breadth-first visit order from ``start`` and each node's dependence on it."""
    order: list[str] = []
    predecessors: dict[str, list[str]] = {start: []}
    distance = {start: 0}
    paths = {start: 1}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        order.append(node)
        for other in sorted(neighbours[node]):
            if other not in distance:
                distance[other] = distance[node] + 1
                predecessors[other], paths[other] = [], 0
                queue.append(other)
            if distance[other] == distance[node] + 1:
                paths[other] += paths[node]
                predecessors[other].append(node)
    dependence = dict.fromkeys(order, 0.0)
    for node in reversed(order):
        for parent in predecessors[node]:
            dependence[parent] += paths[parent] / paths[node] * (1 + dependence[node])
    return order, dependence


def bridge_scores(graph: Hierarchy) -> dict[str, float]:
    """Label propagation followed by unweighted node betweenness on accessible edges."""
    neighbours = _neighbours(graph)
    nodes = sorted(neighbours)
    labels = _labels(nodes, neighbours)
    bridges = {
        node
        for node in nodes
        if len({labels[peer] for peer in neighbours[node]} | {labels[node]}) > 1
    }
    scores = dict.fromkeys(bridges, 0.0)
    if not bridges:
        return scores
    for start in nodes:
        order, dependence = _dependence(start, neighbours)
        for node in reversed(order):
            if node != start and node in scores:
                scores[node] += dependence[node]
    return {node: round(value / 2, 6) for node, value in scores.items()}


def recall_key(path: str, purpose: str) -> str:
    return sha256_json([path, purpose])
