"""Deterministic reports and restricted mirror evidence."""

import datetime as dt
from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import Any

from brain.agency.policy import area_keys
from brain.agency.safeguards import LIMITATION
from brain.attention.alignment import Hierarchy
from brain.history import authorship, changelog
from brain.kernel.io import fileio
from brain.kernel.notes.catalog import Catalog
from brain.kernel.notes.note import Note
from brain.kernel.validation import date_value
from brain.read.find import words_of


def dated(fields: dict[str, Any]) -> dt.date | None:
    for key in ("occurred", "decided_on", "date", "completed_on", "created"):
        if value := date_value(fields.get(key)):
            return value
    return None


def interval(graph: Hierarchy, start: dt.date, end: dt.date) -> dict[str, dict[str, Any]]:
    return {
        path: fields
        for path, fields in graph.records.items()
        if (day := dated(fields)) is not None and start <= day <= end
    }


def meta(graph: Hierarchy, start: dt.date, end: dt.date) -> dict[str, Any]:
    counts: dict[str, Counter[str]] = {}
    context: dict[str, Counter[str]] = {}
    for fields in interval(graph, start, end).values():
        details = fields.get("meta")
        if not isinstance(details, dict):
            continue
        if isinstance(state := details.get("state"), str):
            counts.setdefault(fields["type"], Counter())[state.casefold()] += 1
        for key in ("energy", "confidence", "motive"):
            if details.get(key) is not None:
                context.setdefault(key, Counter())[str(details[key])] += 1
    return {"states_by_type": counts, "context": context, "limitation": LIMITATION}


def cross_layer(graph: Hierarchy, start: dt.date, end: dt.date) -> dict[str, Any]:
    groups: dict[dt.date, set[str]] = {}
    observed: Counter[tuple[str, str]] = Counter()
    for item in interval(graph, start, end).values():
        layer = item.get("layer")
        day = dated(item)
        if item["type"] == "arising" and day is not None and isinstance(layer, str):
            observed[layer, item.get("kind", "unspecified")] += 1
            groups.setdefault(day, set()).add(layer)
    pairs = Counter(pair for layers in groups.values() for pair in combinations(sorted(layers), 2))
    return {
        "observations": [
            {"layer": layer, "kind": kind, "count": total}
            for (layer, kind), total in sorted(observed.items())
        ],
        "same_day_pairs": [
            {"layers": pair, "days": count} for pair, count in sorted(pairs.items())
        ],
        "limitation": LIMITATION,
    }


def lens(root: Path, graph: Hierarchy, start: dt.date, end: dt.date) -> dict[str, Any]:
    areas: Counter[str] = Counter()
    people: Counter[str] = Counter()
    work: Counter[str] = Counter()
    ideas: Counter[str] = Counter()
    states: Counter[str] = Counter()
    catalog = Catalog.scan(root)
    for path, fields in interval(graph, start, end).items():
        if fields["type"] in {"task", "project", "event", "decision"}:
            work[fields["type"]] += 1
        if fields["type"] in {"claim", "note", "source"}:
            ideas[fields["type"]] += 1
        areas.update(graph.records[peer]["title"] for peer in graph.targets(path, "area", "area"))
        for project in graph.targets(path, "project", "project"):
            areas.update(
                graph.records[peer]["title"] for peer in graph.targets(project, "area", "area")
            )
        people.update(
            graph.records[peer]["title"] for peer in graph.targets(path, "people", "person")
        )
        if fields["type"] == "decision":
            work.update(
                f"decision in {area}"
                for area in area_keys(root, catalog, fields, path)
                if any(
                    row["type"] == "area" and row["title"].casefold() == area
                    for row in graph.records.values()
                )
            )
        details = fields.get("meta", {})
        if isinstance(details, dict) and isinstance(details.get("state"), str):
            states[details["state"]] += 1
    return {
        "start": start,
        "end": end,
        "areas": areas,
        "people": people,
        "work": work,
        "ideas": ideas,
        "states": states,
        "limitation": LIMITATION,
    }


def polarity(root: Path, path: str, note_id: str | None) -> list[dict[str, Any]]:
    items = []
    latest: Any = None
    for change in changelog.history(root, path=path, note_id=note_id):
        for item in change.files:
            if item.after is None or not item.path.endswith(".md"):
                continue
            note = Note.parse(item.after)
            if (
                note.frontmatter_error
                or note.get("type") != "polarity"
                or (note_id is not None and note.get("id") != note_id)
                or (note_id is None and item.path != path)
            ):
                continue
            lean = note.get("lean")
            if lean != latest:
                latest = lean
                items.append({"at": change.at, "by": change.by, "lean": lean})
    return items


def mirror(root: Path, graph: Hierarchy, topic: str) -> list[dict[str, Any]]:
    terms = set(words_of(topic))
    ledger = authorship.recorded(root)
    items = []
    for path, fields in sorted(graph.records.items()):
        raw = fileio.read_text(root, path)
        if raw is None or fields.get("source") != "owner":
            continue
        for key, text in authorship.note_sections(raw).items():
            entry = ledger.get(path, {}).get(key)
            if (
                entry is not None
                and entry.text == text
                and entry.owner_text
                and terms.intersection(words_of(f"{fields['title']} {text}"))
            ):
                items.append({"ref": fields["id"] or path, "section": key[0], "text": text})
                if len(items) == 10:
                    return items
    return items


def prompts(graph: Hierarchy, on: dt.date) -> list[dict[str, Any]]:
    recently = on - dt.timedelta(days=1)
    repeated = Counter(
        str(item["title"]).strip().casefold()
        for item in graph.records.values()
        if item["type"] == "arising" and ((day := dated(item)) and recently <= day <= on)
    )
    if repeated and max(repeated.values()) >= 3:
        return [
            {
                "key": "self-pause",
                "source": "self_pause",
                "daily_group": "self",
                "score": (6, 0),
                "message": (
                    "Several similar observations came up recently. You can pause and return later."
                ),
            }
        ]
    cutoff = on - dt.timedelta(days=30)
    referenced = {
        target
        for (source, _), targets in graph.edges.items()
        if (day := dated(graph.records[source])) is not None and cutoff <= day <= on
        for target in targets
    }
    silent = sum(
        item["type"] in {"area", "person"}
        and path not in referenced
        and (day := date_value(item.get("updated")) or dated(item)) is not None
        and day < cutoff
        for path, item in graph.records.items()
    )
    if silent:
        return [
            {
                "key": "self-silent",
                "source": "self_review",
                "daily_group": "self",
                "score": (0, 0),
                "message": (
                    "Some areas or people have no recent records. You can revisit them if useful."
                ),
            }
        ]
    return []
