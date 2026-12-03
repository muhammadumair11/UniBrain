"""Prediction calibration and due reviews."""

import datetime as dt
import json
from collections import defaultdict
from pathlib import Path
from statistics import fmean
from typing import Any

from brain.core.types import Registry
from brain.index.store import open_index
from brain.read.purpose import denied
from brain.read.visibility import Access, Visibility, visibility

Forecast = tuple[float, int]
BUCKETS = 5


def _summary(forecasts: list[Forecast]) -> dict[str, Any]:
    buckets: list[list[Forecast]] = [[] for _ in range(BUCKETS)]
    for probability, outcome in forecasts:
        buckets[min(int(probability * BUCKETS), BUCKETS - 1)].append((probability, outcome))
    return {
        "scored": len(forecasts),
        "brier_score": fmean((p - y) ** 2 for p, y in forecasts) if forecasts else None,
        "buckets": [
            {
                "from": index / BUCKETS,
                "to": (index + 1) / BUCKETS,
                "count": len(points),
                "mean_probability": fmean(p for p, _ in points) if points else None,
                "observed_rate": fmean(y for _, y in points) if points else None,
            }
            for index, points in enumerate(buckets)
        ],
    }


def calibration(
    root: Path,
    registry: Registry,
    *,
    access: Access,
    purpose: str | None,
) -> dict[str, Any]:
    with open_index(root, registry) as db:
        rows = db.execute(
            "SELECT path, title, sensitivity, status, frontmatter, type FROM notes"
            " WHERE type IN ('prediction', 'area') ORDER BY path"
        ).fetchall()
        linked_areas = dict(
            db.execute(
                "SELECT src, dst FROM links WHERE field = 'area' AND status = 'resolved'"
                " ORDER BY src, seq"
            ).fetchall()
        )
    areas: dict[str, str] = {}
    groups: dict[str | None, list[Forecast]] = defaultdict(list)
    forecasts: list[Forecast] = []
    excluded = {"open": 0, "unresolvable": 0, "invalid": 0}
    for row in rows:
        if visibility(row["sensitivity"], access) is not Visibility.FULL:
            continue
        fields = json.loads(row["frontmatter"])
        if fields.get("encrypted") is True or denied(fields.get("use_limits"), purpose):
            continue
        if row["type"] == "area":
            areas[row["path"]] = row["title"]
            continue
        outcome = fields.get("outcome")
        probability = fields.get("probability")
        if row["status"] != "resolved":
            excluded["open"] += 1
        elif outcome == "unresolvable":
            excluded["unresolvable"] += 1
        elif outcome not in ("true", "false") or not _valid_probability(probability):
            excluded["invalid"] += 1
        else:
            forecast = (float(probability), int(outcome == "true"))
            forecasts.append(forecast)
            groups[linked_areas.get(row["path"])].append(forecast)

    unassigned = []
    by_area = []
    for path, points in sorted(groups.items(), key=lambda group: group[0] or ""):
        if path is None or path not in areas:
            unassigned.extend(points)
        else:
            by_area.append({"path": path, "title": areas[path], **_summary(points)})
    if unassigned:
        by_area.append({"path": None, "title": "Unassigned", **_summary(unassigned)})
    return {"overall": _summary(forecasts), "areas": by_area, "excluded": excluded}


def _valid_probability(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and 0 <= value <= 1


def due_reviews(
    root: Path,
    registry: Registry,
    *,
    on: dt.date,
    access: Access,
    purpose: str | None,
) -> list[dict[str, str]]:
    with open_index(root, registry) as db:
        rows = db.execute(
            "SELECT path, title, type, sensitivity, status, frontmatter FROM notes"
            " WHERE type IN ('prediction', 'decision')"
        ).fetchall()
    items = []
    for row in rows:
        if (
            row["status"] in ("resolved", "reviewed")
            or visibility(row["sensitivity"], access) is not Visibility.FULL
        ):
            continue
        fields = json.loads(row["frontmatter"])
        if denied(fields.get("use_limits"), purpose):
            continue
        due = fields.get("resolve_by" if row["type"] == "prediction" else "review_on")
        try:
            due_date = dt.date.fromisoformat(due)
        except (TypeError, ValueError):
            continue
        if due_date <= on:
            items.append(
                {
                    "path": row["path"],
                    "title": row["title"],
                    "type": row["type"],
                    "due_on": due_date.isoformat(),
                }
            )
    return sorted(items, key=lambda item: (item["due_on"], item["path"]))
