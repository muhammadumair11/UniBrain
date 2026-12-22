"""Deterministic dashboard projections."""

import datetime as dt
import json
import sqlite3
from collections import Counter
from collections.abc import Iterator
from typing import Any, Literal

from brain.history import changelog
from brain.index.store import Index
from brain.kernel.access.purpose import denied
from brain.kernel.blocks.digest import sha256_bytes
from brain.kernel.notes.note import FrontmatterState, Note
from brain.kernel.types import Registry
from brain.kernel.validation import date_value
from brain.loop import garden
from brain.read.reader import read_note
from brain.secrets.notes import is_encrypted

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


def atlas(index: Index, registry: Registry, *, city: bool = False) -> dict[str, Any]:
    """Return the visible records and their declared links for the atlas."""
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
        if city:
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
    """Read a visible atlas record at its exact indexed path."""
    with index.connect(registry) as db:
        if next(_visible_rows(db, path), None) is None:
            return None
    result = read_note(index, registry, path, depth="full", purpose=PURPOSE)
    if not result.ok or result.path != path or result.withheld or result.issues:
        return None
    return {"path": path, "properties": result.properties, "text": result.text}


ATTACHMENT_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".txt": "text/plain",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
MAX_ATTACHMENT = 25 * 1024 * 1024


def attachment(index: Index, registry: Registry, record: str) -> tuple[bytes, str, str] | None:
    """Read a registered file by document record, never by a browser-supplied file path."""
    root = index.root
    with index.connect(registry) as db:
        db.execute("BEGIN")
        entry = next(_visible_rows(db, record), None)
        if entry is None or entry["type"] not in {"document", "source"}:
            return None
        rows = db.execute(
            "SELECT f.path, f.sha256, f.size FROM links l JOIN files f ON f.path = l.dst "
            "WHERE l.src = ? AND l.field = 'file' AND l.status = 'resolved' AND f.is_note = 0",
            (record,),
        ).fetchall()
        if len(rows) != 1 or rows[0]["size"] > MAX_ATTACHMENT:
            return None
        relative, digest, _ = rows[0]
        visible = {row["path"] for row in _visible_rows(db)}
        if any(
            row["src"] not in visible
            for row in db.execute("SELECT src FROM links WHERE dst = ?", (relative,))
        ):
            return None
    path = (root / relative).resolve()
    media = ATTACHMENT_TYPES.get(path.suffix.lower())
    if media is None or not path.is_relative_to(root.resolve()) or not path.is_file():
        return None
    with path.open("rb") as handle:
        data = handle.read(MAX_ATTACHMENT + 1)
    if len(data) > MAX_ATTACHMENT or sha256_bytes(data) != digest:
        return None
    return data, media, path.name


def revision_history(index: Index, registry: Registry, path: str) -> dict[str, Any] | None:
    """Show only revisions of this record that were visible at the time."""
    root = index.root
    with index.connect(registry) as db:
        row = next(_visible_rows(db, path), None)
    if row is None:
        return None
    record_id = row["id"]

    def visible_version(raw: str | None) -> bool:
        if raw is None:
            return True
        note = Note.parse(raw)
        if (
            note.frontmatter_error is not None
            or note.state is FrontmatterState.UNCLOSED
            or is_encrypted(note)
        ):
            return False
        kind = note.get("type")
        if kind == "secret":
            return False
        if note.get("id") != record_id:
            return False
        default = (
            registry[kind].sensitivity_default.value
            if isinstance(kind, str) and kind in registry
            else "personal"
        )
        level = note.get("sensitivity", default)
        return level in ("public", "personal") and not denied(note.get("use_limits"), PURPOSE)

    entries = []
    for item in reversed(changelog.history(root, note_id=record_id, path=path)):
        versions = [
            change
            for change in item.files
            if change.path == path
            or (
                record_id is not None
                and any(
                    raw is not None
                    and (note := Note.parse(raw)).frontmatter_error is None
                    and note.get("id") == record_id
                    for raw in (change.before, change.after)
                )
            )
        ]
        if versions and all(
            visible_version(change.before) and visible_version(change.after) for change in versions
        ):
            entries.append({"id": item.id, "at": item.at, "by": item.by, "op": item.op})
    return {"total": len(entries), "changes": entries[:50]}


def health(index: Index, registry: Registry) -> dict[str, Any]:
    """Explain link gaps and Gardener review dates without running maintenance."""
    root = index.root
    today = dt.date.today()
    with index.connect(registry) as db:
        db.execute("BEGIN")
        visible = {row["path"]: row for row in _visible_rows(db)}
        connected: set[str] = set()
        findings = []
        for link in db.execute(
            "SELECT src, dst, status, target, field, line FROM links ORDER BY src, seq"
        ):
            path = link["src"]
            if path not in visible:
                continue
            if link["dst"] in visible and link["dst"] != path:
                connected.update((path, link["dst"]))
            if link["status"] == "missing":
                findings.append({"kind": "Missing reference", "path": path, "evidence": dict(link)})
        for path, row in visible.items():
            props = json.loads(row["frontmatter"])
            for field in ("review_by", "review_after"):
                due = date_value(props.get(field))
                if due and due < today:
                    findings.append(
                        {
                            "kind": "Review overdue",
                            "path": path,
                            "evidence": {field: due.isoformat()},
                        }
                    )
            if path not in connected:
                findings.append(
                    {"kind": "No links to visible records", "path": path, "evidence": {}}
                )
    timing = garden.schedule(root, today)
    return {"date": today.isoformat(), "schedule": timing, "findings": findings}


def reflection(index: Index, registry: Registry) -> dict[str, Any]:
    """Present recorded aspirations and current observations, with visible evidence edges."""
    with index.connect(registry) as db:
        db.execute("BEGIN")
        visible = {row["path"]: row for row in _visible_rows(db)}
        items: dict[str, Any] = {}
        for path, row in visible.items():
            props = json.loads(row["frontmatter"])
            kind = row["type"]
            if kind not in {"aspiration", "portrait", "value", "goal", "reflection"}:
                continue
            if kind == "portrait" and (
                props.get("vetoed") or row["status"] not in {"standing", "contested"}
            ):
                continue
            items[path] = {
                "path": path,
                "title": row["title"],
                "type": kind,
                "status": row["status"],
                "date": row["updated"] or row["created"],
                "fields": {
                    key: props[key]
                    for key in ("statement", "owner_reply", "evidence_reason")
                    if key in props
                },
                "links": [],
            }
        for link in db.execute(
            "SELECT src, dst, relation, field, line FROM links "
            "WHERE status='resolved' ORDER BY src, seq"
        ):
            if link["src"] in visible and link["dst"] in visible:
                for path, related in ((link["src"], link["dst"]), (link["dst"], link["src"])):
                    if path in items:
                        items[path]["links"].append(
                            {**dict(link), "path": related, "title": visible[related]["title"]}
                        )
    return {"records": list(items.values())}


def garden_suggestions(index: Index, registry: Registry) -> dict[str, Any]:
    """Return suggestions with both Gardener and dashboard visibility applied."""
    return garden.plan(index, registry, budget=40, purpose=PURPOSE)
