"""The gap report: each aspiration against what was actually done.

For every aspiration, the engine finds recorded activity closest in meaning to the behaviours
in `looks_like`. Reflections and intentions are reported separately. Similarity is a way to
find evidence for review, and the underlying record determines what happened.
"""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from brain.agency.policy import related as linked_paths
from brain.index.store import Index, catalog_from_index
from brain.kernel.access.purpose import denied
from brain.kernel.access.visibility import LOCKED, Access, Visibility, visibility
from brain.kernel.notes.catalog import Catalog
from brain.kernel.types import Registry
from brain.kernel.validation import date_value
from brain.meaning import store as meaning

ACTIVITY = ("action", "event", "task")
REFLECTION = ("journal", "conversation", "arising", "intent")
MATCH = 0.2


def gap(
    index: Index,
    registry: Registry,
    *,
    start: dt.date,
    end: dt.date,
    access: Access = LOCKED,
    purpose: str | None = None,
) -> list[dict[str, Any]]:
    root = index.root
    embedder = meaning.refresh(index, registry)
    with index.connect(registry, refresh_first=False) as db:
        catalog = catalog_from_index(db)
        rows = db.execute(
            "SELECT path, title, type, created, status, frontmatter, sensitivity FROM notes"
        ).fetchall()
    aspirations = []
    activity: dict[str, dict[str, Any]] = {}
    reflection: dict[str, dict[str, Any]] = {}
    progress_evidence: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for row in rows:
        if visibility(row["sensitivity"], access) is not Visibility.FULL:
            continue
        fields = json.loads(row["frontmatter"] or "{}")
        if denied(fields.get("use_limits"), purpose):
            continue
        kind = row["type"]
        if kind == "aspiration":
            aspirations.append((row, fields))
            continue
        if kind not in (*ACTIVITY, *REFLECTION) or (kind == "task" and row["status"] != "done"):
            continue
        date_field = {"task": "completed_on", "arising": "occurred"}.get(kind, "date")
        day = date_value(fields.get(date_field) or row["created"])
        if day is not None and start <= day <= end:
            target = activity if kind in ACTIVITY else reflection
            target[row["path"]] = {"title": row["title"], "type": kind, "date": day.isoformat()}
            if kind in ACTIVITY and date_value(fields.get(date_field)) is not None:
                _record_progress(catalog, fields, row["path"], activity, progress_evidence)

    vectors = meaning.read_vectors(root, set(activity) | set(reflection), embedder)
    activity_vectors = {path: chunks for path, chunks in vectors.items() if path in activity}
    reflection_vectors = {path: chunks for path, chunks in vectors.items() if path in reflection}
    report = []
    for row, fields in sorted(aspirations, key=lambda item: item[0]["path"]):
        wanted = " ".join(
            [str(fields.get("statement", "")), *map(str, fields.get("looks_like") or [])]
        ).strip()
        query = embedder.embed([wanted]) if wanted and vectors else []
        close = (
            meaning.rank(activity_vectors, query, limit=len(activity), min_score=MATCH)
            if query
            else []
        )
        related = meaning.rank(reflection_vectors, query, limit=5, min_score=MATCH) if query else []
        observations = progress_evidence.get(
            row["path"], {"completed": [], "missed": [], "conflicting": []}
        )
        for notes in observations.values():
            notes.sort(key=lambda note: (note["date"], note["path"]))
        target_count = fields.get("target_count")
        target_days = fields.get("target_period_days")
        target_applies = (
            type(target_count) is int
            and target_count > 0
            and type(target_days) is int
            and target_days == (end - start).days + 1
        )
        completed_count = len(observations["completed"])
        status = "recorded" if completed_count or observations["missed"] else "unknown"
        if target_applies and completed_count >= target_count:
            status = "met"
        report.append(
            {
                "aspiration": row["title"],
                "path": row["path"],
                "statement": fields.get("statement"),
                "criteria": fields.get("looks_like") or [],
                "priority": fields.get("priority"),
                "activity": len(activity),
                "matching": len(close),
                "progress": {
                    "status": status,
                    "target_count": target_count,
                    "target_period_days": target_days,
                    "target_applies": target_applies,
                    "completed_count": completed_count,
                    **observations,
                },
                "evidence": [
                    {**activity[path], "path": path, "score": score} for path, score in close[:5]
                ],
                "related_reflections": [
                    {**reflection[path], "path": path, "score": score} for path, score in related
                ],
            }
        )
    return sorted(report, key=lambda item: (-int(item["priority"] or 0), item["aspiration"]))


def _record_progress(
    catalog: Catalog,
    fields: dict[str, Any],
    path: str,
    activity: dict[str, dict[str, Any]],
    progress_evidence: dict[str, dict[str, list[dict[str, Any]]]],
) -> None:
    """File one dated activity under each aspiration it supports or missed."""
    supported = linked_paths(catalog, fields, path, "supports_aspirations")
    missed = linked_paths(catalog, fields, path, "missed_aspirations")
    for aspiration in supported | missed:
        outcome = "completed" if aspiration in supported else "missed"
        if aspiration in supported and aspiration in missed:
            outcome = "conflicting"
        observations = progress_evidence.setdefault(
            aspiration, {"completed": [], "missed": [], "conflicting": []}
        )
        observations[outcome].append({**activity[path], "path": path})
