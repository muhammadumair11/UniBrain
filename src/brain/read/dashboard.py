"""Deterministic dashboard projections."""

import datetime as dt
import json
import sqlite3
from collections import Counter
from collections.abc import Iterator
from typing import Any, Literal

from brain.index.store import Index
from brain.kernel.access.purpose import denied
from brain.kernel.types import Registry
from brain.kernel.validation import date_value
from brain.read.reader import read_note

PURPOSE = "dashboard overview"
ActivityMetric = Literal["created", "last_updated"]


def _visible_rows(db: sqlite3.Connection, path: str | None = None) -> Iterator[sqlite3.Row]:
    query = (
        "SELECT path, id, title, type, created, updated, frontmatter, status FROM notes "
        "WHERE problem IS NULL AND sensitivity IN ('public', 'personal')"
    )
    rows = (
        db.execute(query + " ORDER BY path")
        if path is None
        else db.execute(query + " AND path = ?", (path,))
    )
    for row in rows:
        if not denied(json.loads(row["frontmatter"]).get("use_limits"), PURPOSE):
            yield row


def _activity_dates(row: sqlite3.Row) -> tuple[dt.date | None, dt.date | None]:
    created = date_value(row["created"])
    updated = date_value(row["updated"])
    return created, updated if updated != created else None


def overview(index: Index, registry: Registry, end: dt.date, days: int) -> dict[str, Any]:
    """Project visible records and recorded dates without changing source records."""
    if not 1 <= days <= 90:
        raise ValueError("days must be between 1 and 90")
    start = end - dt.timedelta(days=days - 1)
    dates = [start + dt.timedelta(days=offset) for offset in range(days)]
    activity = {day: {"created": 0, "last_updated": 0} for day in dates}
    counts: Counter[str] = Counter()
    recent: list[dict[str, str]] = []
    with index.connect(registry) as db:
        for row in _visible_rows(db):
            kind = row["type"] or "untyped"
            counts[kind] += 1
            created, updated = _activity_dates(row)
            if created is not None and created in activity:
                activity[created]["created"] += 1
            if updated is not None and updated in activity:
                activity[updated]["last_updated"] += 1
            latest = max((day for day in (created, updated) if day is not None), default=None)
            if latest is not None and start <= latest <= end:
                recent.append(
                    {
                        "path": row["path"],
                        "title": row["title"],
                        "type": kind,
                        "date": latest.isoformat(),
                    }
                )
    recent.sort(key=lambda item: (-dt.date.fromisoformat(item["date"]).toordinal(), item["path"]))
    return {
        "schema_version": 1,
        "period": {"start": start.isoformat(), "end": end.isoformat(), "days": days},
        "record_counts": dict(sorted(counts.items())),
        "activity": [{"date": day.isoformat(), **activity[day]} for day in dates],
        "recent_records": recent[:12],
        "recent_total": len(recent),
    }


def activity_evidence(
    index: Index,
    registry: Registry,
    day: dt.date,
    metric: ActivityMetric,
    *,
    offset: int,
    limit: int,
) -> dict[str, Any]:
    """Trace an activity cell to the frontmatter fields counted by overview."""
    rules = {
        "created": "Recorded creation date equals the selected day.",
        "last_updated": "Recorded update date equals the selected day and differs from creation.",
    }
    field = "created" if metric == "created" else "updated"
    entries: list[dict[str, Any]] = []
    total = 0
    with index.connect(registry) as db:
        for row in _visible_rows(db):
            created, updated = _activity_dates(row)
            if (created if metric == "created" else updated) != day:
                continue
            if offset <= total < offset + limit:
                fields = {field: row[field]}
                if field == "updated":
                    fields["created"] = row["created"]
                entries.append(
                    {
                        "id": row["id"],
                        "path": row["path"],
                        "title": row["title"],
                        "type": row["type"] or "untyped",
                        "frontmatter": fields,
                    }
                )
            total += 1
    return {
        "schema_version": 1,
        "date": day.isoformat(),
        "metric": metric,
        "rule": rules[metric],
        "total": total,
        "records": entries,
        "next_offset": offset + len(entries) if offset + len(entries) < total else None,
    }


CITY_FIELDS = (
    "kind",
    "date",
    "deadline",
    "due",
    "completed_on",
    "phase",
    "last_contact",
    "confidence",
    "probability",
    "resolve_by",
    "review_on",
    "intensity",
    "energy",
    "year",
    "options",
    "choice",
    "unconfirmed",
    "facts",
)


def vault_graph(index: Index, registry: Registry) -> dict[str, Any]:
    """Return the visible records and their declared links for the city."""
    with index.connect(registry) as db:
        db.execute("BEGIN")
        rows = list(_visible_rows(db))
        records = [
            {
                key: row[key]
                for key in ("path", "id", "title", "type", "created", "updated", "status")
            }
            for row in rows
        ]
        revisions = dict(db.execute("SELECT path, sha256 FROM files WHERE is_note = 1"))
        # Only the fields used to place and draw objects. Note bodies stay on demand.
        for row, record in zip(rows, records, strict=True):
            fields = json.loads(row["frontmatter"])
            record["revision"] = revisions.get(row["path"])
            record["details"] = {key: fields[key] for key in CITY_FIELDS if key in fields}
        by_path = {record["path"]: record for record in records}
        for row in db.execute("SELECT path, tag FROM tags ORDER BY path, tag"):
            if row["path"] in by_path:
                by_path[row["path"]].setdefault("tags", []).append(row["tag"])
        visible = {record["path"] for record in records}
        links = [
            dict(row)
            for row in db.execute(
                "SELECT src, dst, relation, field, line, target, heading FROM links "
                "WHERE status = 'resolved' ORDER BY src, seq"
            )
            if row["src"] in visible and row["dst"] in visible
        ]
    return {"schema_version": 1, "records": records, "links": links}


def record_source(index: Index, registry: Registry, path: str) -> dict[str, Any] | None:
    """Read a visible record at its exact indexed path."""
    with index.connect(registry) as db:
        if next(_visible_rows(db, path), None) is None:
            return None
    result = read_note(index, registry, path, depth="full", purpose=PURPOSE)
    if not result.ok or result.path != path or result.withheld or result.issues:
        return None
    return {"path": path, "properties": result.properties, "text": result.text}
