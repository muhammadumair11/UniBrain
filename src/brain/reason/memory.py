"""Structural claim conflicts, profile drift, and review candidates."""

import datetime as dt
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from itertools import combinations
from pathlib import Path
from typing import Any

from brain.history.changelog import ConflictError
from brain.history.state import digest
from brain.index.rulebook import load
from brain.index.store import Index, catalog_from_index
from brain.kernel.access.purpose import denied
from brain.kernel.access.visibility import LOCKED, Access, Visibility, visibility
from brain.kernel.io import fileio
from brain.kernel.notes.catalog import Catalog
from brain.kernel.notes.links import property_links
from brain.kernel.notes.note import Note
from brain.kernel.types import Registry
from brain.kernel.validation import date_value, valid_on

PROFILE_TYPES = ("profile", "goal", "value", "preference")
USAGE_FILE = "_brain/state/usage.sqlite3"


def _visible(row: sqlite3.Row, fields: dict[str, Any], access: Access, purpose: str | None) -> bool:
    return (
        visibility(row["sensitivity"], access) is Visibility.FULL
        and not fields.get("encrypted")
        and not denied(fields.get("use_limits"), purpose)
    )


def _claim_groups(
    catalog: Catalog,
    visible: dict[str, sqlite3.Row],
    claims: dict[str, Any],
    superseded: set[str],
) -> dict[tuple[str, str, str], list[dict[str, Any]]]:
    """Group current claims by subject and field."""
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for path, fields in claims.items():
        subject, field, value = (fields.get(name) for name in ("subject", "field", "value"))
        if path in superseded or not all(
            isinstance(item, str) and item.strip() for item in (subject, field, value)
        ):
            continue
        links = property_links({"subject": subject})
        if links:
            resolved = catalog.resolve(links[0], path).path
            if resolved is None or resolved not in visible:
                continue
            key = ("link", resolved, field.strip().casefold())
            subject = visible[resolved]["title"]
        else:
            key = ("label", subject.strip().casefold(), field.strip().casefold())
        groups[key].append(
            {
                "id": visible[path]["id"],
                "path": path,
                "title": visible[path]["title"],
                "subject": subject.strip(),
                "field": field.strip(),
                "value": value.strip(),
            }
        )
    return groups


def contradictions(
    index: Index,
    registry: Registry,
    *,
    on: dt.date,
    access: Access,
    purpose: str | None,
    limit: int,
) -> dict[str, Any]:
    with index.connect(registry) as db:
        catalog = catalog_from_index(db)
        visible: dict[str, sqlite3.Row] = {}
        claims: dict[str, Any] = {}
        for row in db.execute("SELECT * FROM notes ORDER BY path"):
            fields = json.loads(row["frontmatter"])
            if not _visible(row, fields, access, purpose):
                continue
            visible[row["path"]] = row
            if row["type"] == "claim" and valid_on(fields, on):
                claims[row["path"]] = fields
        superseded = {
            row["dst"]
            for row in db.execute(
                "SELECT src, dst FROM links WHERE relation = 'supersedes' AND status = 'resolved'"
            )
            if row["src"] in claims and row["src"] != row["dst"]
        }

    groups = _claim_groups(catalog, visible, claims, superseded)

    items: list[dict[str, Any]] = []
    for group in sorted(groups.values(), key=lambda records: records[0]["path"]):
        values: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for claim in group:
            values[claim["value"].casefold()].append(claim)
        for left, right in combinations(values.values(), 2):
            for first in left:
                for second in right:
                    if len(items) == limit:
                        return {"on": on, "items": items, "truncated": True}
                    items.append(
                        {
                            "subject": first["subject"],
                            "field": first["field"],
                            "claims": [first, second],
                        }
                    )
    return {"on": on, "items": items, "truncated": False}


def profile_records(index: Index, registry: Registry, on: dt.date) -> dict[str, Any]:
    root = index.root
    records = {}
    with index.connect(registry) as db:
        catalog = catalog_from_index(db)
        for row in db.execute(
            "SELECT n.*, f.sha256 FROM notes n JOIN files f ON n.path = f.path"
            " WHERE n.type IN (?, ?, ?, ?) ORDER BY n.path",
            PROFILE_TYPES,
        ):
            fields = json.loads(row["frontmatter"])
            if not _visible(row, fields, LOCKED, None) or not valid_on(fields, on):
                continue
            text = fileio.read_text(root, row["path"])
            if text is None or digest(text) != row["sha256"]:
                raise ConflictError("A profile record changed during capture. Retry the snapshot.")
            key = catalog.id_for_path(row["path"]) or row["path"]
            names = registry[row["type"]].fields if row["type"] in registry else {}
            records[key] = {
                "type": row["type"],
                "title": row["title"],
                "body": Note.parse(text).body,
                **{
                    name: fields[name]
                    for name in (*names, "status", "valid_from", "valid_to")
                    if name in fields
                },
            }
    return records


def drift(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    differences = []
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        if old is None or new is None:
            differences.append(
                {
                    "record": key,
                    "change": "added" if old is None else "removed",
                    "before": old,
                    "after": new,
                }
            )
            continue
        fields = {
            name: {"before": old.get(name), "after": new.get(name)}
            for name in sorted(old.keys() | new.keys())
            if old.get(name) != new.get(name)
        }
        differences.append(
            {
                "record": key,
                "change": "modified",
                "type": new["type"],
                "title": new["title"],
                "fields": fields,
            }
        )
    return differences


def _usage(root: Path) -> sqlite3.Connection:
    path = fileio.vault_path(root, USAGE_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(path)


def mark_read(root: Path, key: str, on: dt.date) -> None:
    with closing(_usage(root)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS reads (record TEXT PRIMARY KEY, used_on TEXT)")
        db.execute(
            "INSERT INTO reads VALUES (?, ?) ON CONFLICT(record) DO UPDATE SET"
            " used_on = max(reads.used_on, excluded.used_on)",
            (key, on.isoformat()),
        )


def forget_review(
    index: Index,
    registry: Registry,
    *,
    on: dt.date,
    access: Access,
    purpose: str | None,
    limit: int,
) -> dict[str, Any]:
    root = index.root
    half_life = load(root).activation_half_life_days
    reads: dict[str, str] = {}
    if fileio.vault_path(root, USAGE_FILE).exists():
        with closing(_usage(root)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'reads'").fetchone():
                reads = dict(db.execute("SELECT record, used_on FROM reads"))

    items = []
    with index.connect(registry) as db:
        catalog = catalog_from_index(db)
        for row in db.execute("SELECT * FROM notes ORDER BY path"):
            fields = json.loads(row["frontmatter"])
            if not _visible(row, fields, access, purpose) or row["status"] == "archived":
                continue
            key = catalog.id_for_path(row["path"]) or row["path"]
            dates = [date_value(fields.get(name)) for name in ("created", "updated")]
            dates.append(date_value(reads.get(key)))
            recent = max((date for date in dates if date is not None), default=None)
            score = 2 ** (-max(0, (on - recent).days) / half_life) if recent else None
            review = date_value(fields.get("review_after"))
            reasons = []
            if row["type"] == "person" and review is None:
                reasons.append("missing-review-date")
            if review is not None and review <= on:
                reasons.append("review-due")
            if score is not None and score <= 0.5:
                reasons.append("fading")
            if reasons:
                items.append(
                    {
                        "path": row["path"],
                        "title": row["title"],
                        "type": row["type"],
                        "activation": score,
                        "last_activity": recent,
                        "review_after": review,
                        "reasons": reasons,
                    }
                )
    items.sort(key=lambda item: (item["activation"] is None, item["activation"] or 0, item["path"]))
    return {"on": on, "half_life_days": half_life, "total": len(items), "items": items[:limit]}
