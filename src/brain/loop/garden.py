"""The gardener's work list and report .

`plan` lists, in priority order, what would improve the graph: long notes not yet split into
ideas, unconfirmed people, likely duplicate people, close pairs of notes with no link, and facts
past their review date. It changes nothing. The garden skill does the work through the
normal write tools and `report` leaves a dated note of what it did in `_brain/garden/`.
"""

from __future__ import annotations

import datetime as dt
import difflib
import json
import sqlite3
from pathlib import Path
from typing import Any

from ruamel.yaml.error import YAMLError

from brain.index.store import Index
from brain.kernel.access.purpose import denied
from brain.kernel.access.visibility import LOCKED, Access, Visibility, visibility
from brain.kernel.blocks.yaml_text import load_yaml
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.kernel.notes.note import Note
from brain.kernel.types import Registry
from brain.meaning import store as meaning
from brain.meaning.embed import Embedder
from brain.people.resolve import fold

SPLITTABLE = ("note", "conversation", "source", "journal", "event")
LONG = 400  # characters of text before a note is worth splitting into ideas
REPORTS = "_brain/garden"
SETTINGS = "_brain/garden.yaml"
PURPOSE = "maintain vault"
JOBS = ("split", "confirm_people", "duplicate_people", "link", "contradictions", "stale")


def _positive(value: Any, default: int, maximum: int) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return min(value, maximum)
    return default


def schedule(root: Path, today: dt.date | None = None) -> dict[str, Any]:
    """When the gardener should run next: `_brain/garden.yaml` every_days and budget."""
    today = today or dt.date.today()
    raw = fileio.read_text(root, SETTINGS)
    try:
        data = load_yaml(raw) if raw else None
    except YAMLError as exc:
        raise ValueError("Invalid _brain/garden.yaml") from exc
    data = data if isinstance(data, dict) else {}
    every = _positive(data.get("every_days"), 7, 3650)
    last_path = latest(root)
    last = dt.date.fromisoformat(Path(last_path).stem) if last_path else None
    return {
        "every_days": every,
        "budget": _positive(data.get("budget"), 200, 1000),
        "role": str(data.get("role", "gardener")),
        "last_run": last.isoformat() if last else None,
        "due": last is None or (today - last).days >= every,
    }


def plan(
    index: Index,
    registry: Registry,
    *,
    budget: int | None = None,
    due_only: bool = False,
    access: Access = LOCKED,
    today: dt.date | None = None,
    purpose: str = PURPOSE,
) -> dict[str, Any]:
    root = index.root
    today = today or dt.date.today()
    timing = schedule(root, today)
    limit = min(max(1, budget), timing["budget"]) if budget is not None else timing["budget"]
    work: dict[str, list[dict[str, Any]]] = {job: [] for job in JOBS}
    if due_only and not timing["due"]:
        return {"budget": limit, "schedule": timing, "work": work, "total": 0}
    embedder = meaning.refresh(index, registry)
    with index.connect(registry, refresh_first=False) as db:
        notes, metadata = _visible_notes(db, access, purpose)
        sources = {
            r["dst"]
            for r in db.execute(
                "SELECT src, dst FROM links WHERE relation = 'from_source' AND status = 'resolved'"
            )
            if r["src"] in notes and r["dst"] in notes
        }
        linked, contradictions = _resolved_links(db, notes)
        sizes = dict(db.execute("SELECT path, size FROM files"))
    work["contradictions"] = [{"paths": list(pair)} for pair in sorted(contradictions)]
    _note_work(root, notes, metadata, sources, sizes, today, work)
    work["duplicate_people"] += _duplicate_people(notes)
    work["link"] = _link_work(root, notes, linked, embedder, limit)
    remaining = limit
    for key in work:
        work[key] = work[key][: max(0, remaining)]
        remaining -= len(work[key])
    return {
        "budget": limit,
        "schedule": timing,
        "work": work,
        "total": sum(len(v) for v in work.values()),
    }


def _visible_notes(
    db: sqlite3.Connection, access: Access, purpose: str
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Notes the gardener may read for this purpose, with their parsed properties."""
    notes: dict[str, Any] = {}
    metadata: dict[str, dict[str, Any]] = {}
    for row in db.execute("SELECT * FROM notes ORDER BY path"):
        props = json.loads(row["frontmatter"] or "{}")
        if (
            row["type"] != "secret"
            and not props.get("encrypted")
            and visibility(row["sensitivity"], access) is Visibility.FULL
            and not denied(props.get("use_limits"), PURPOSE)
            and not denied(props.get("use_limits"), purpose)
            and (purpose == PURPOSE or row["problem"] is None)
        ):
            notes[row["path"]] = row
            metadata[row["path"]] = props
    return notes, metadata


def _resolved_links(
    db: sqlite3.Connection, notes: dict[str, Any]
) -> tuple[dict[str, set[str]], set[tuple[str, str]]]:
    """Each visible note's linked neighbours, and pairs that contradict each other."""
    linked: dict[str, set[str]] = {}
    contradictions = set()
    for left, right, relation in db.execute(
        "SELECT src, dst, relation FROM links WHERE status = 'resolved'"
    ):
        if left in notes and right in notes:
            linked.setdefault(left, set()).add(right)
            linked.setdefault(right, set()).add(left)
            if relation in {"contradicts", "challenges"} and left != right:
                contradictions.add((min(left, right), max(left, right)))
    return linked, contradictions


def _note_work(
    root: Path,
    notes: dict[str, Any],
    metadata: dict[str, dict[str, Any]],
    sources: set[str],
    sizes: dict[str, int],
    today: dt.date,
    work: dict[str, list[dict[str, Any]]],
) -> None:
    """Add long notes to split, people to confirm and facts past review to `work`."""
    for path, row in sorted(notes.items()):
        fields = metadata[path]
        if row["type"] in SPLITTABLE and sizes.get(path, 0) > LONG and path not in sources:
            raw = fileio.read_text(root, path)
            if raw and len(Note.parse(raw).body.strip()) > LONG:
                work["split"].append({"path": path, "title": row["title"]})
        if row["type"] == "person" and fields.get("unconfirmed"):
            work["confirm_people"].append({"path": path, "title": row["title"]})
        for key in ("review_by", "review_after"):
            value = fields.get(key)
            if isinstance(value, str):
                try:
                    due = dt.date.fromisoformat(value[:10])
                except ValueError:
                    continue
                if due < today:
                    work["stale"].append(
                        {"path": path, "title": row["title"], key: due.isoformat()}
                    )


def _duplicate_people(notes: dict[str, Any]) -> list[dict[str, Any]]:
    found = []
    people = sorted((p, fold(r["title"])) for p, r in notes.items() if r["type"] == "person")
    for position, (left, left_name) in enumerate(people):
        for right, right_name in people[position + 1 :]:
            if difflib.SequenceMatcher(None, left_name, right_name).ratio() >= 0.85:
                found.append(
                    {
                        "paths": [left, right],
                        "titles": [notes[left]["title"], notes[right]["title"]],
                    }
                )
    return found


def _link_work(
    root: Path,
    notes: dict[str, Any],
    linked: dict[str, set[str]],
    embedder: Embedder,
    limit: int,
) -> list[dict[str, Any]]:
    """Close pairs of recent notes that are not linked yet, closest first."""
    vectors = meaning.read_vectors(
        root,
        {path for path, row in notes.items() if row["type"] in (*SPLITTABLE, "idea", "claim")},
        embedder,
    )
    recent = sorted(
        vectors,
        key=lambda p: (notes[p]["created"] or "", p),
        reverse=True,
    )[: max(40, 2 * limit)]
    pairs: dict[tuple[str, str], float] = {}
    for path in recent:
        existing = linked.get(path, set())
        for other, score in meaning.rank(
            {key: chunks for key, chunks in vectors.items() if key not in existing},
            vectors[path],
            limit=3,
            min_score=0.60,
            exclude=path,
        ):
            pair = (min(path, other), max(path, other))
            pairs[pair] = max(score, pairs.get(pair, 0.0))
    return [
        {"paths": list(pair), "score": score}
        for pair, score in sorted(pairs.items(), key=lambda item: (-item[1], item[0]))
    ]


def report(root: Path, text: str, *, by: str, today: dt.date | None = None) -> str:
    """Write the gardener's dated report and return its path."""
    day = (today or dt.date.today()).isoformat()
    path = f"{REPORTS}/{day}.md"
    with vault_lock(root, by=by):
        previous = fileio.read_text(root, path)
        entry = f"## Run by {by}\n\n{text.strip()}\n"
        if previous is None:
            fileio.write_new(root, path, f"# Garden report {day}\n\n{entry}")
        elif not previous.endswith(entry):
            fileio.replace(root, path, previous + "\n" + entry)
    return path


def latest(root: Path) -> str | None:
    folder = fileio.vault_path(root, REPORTS)
    if folder.is_dir():
        for path in sorted(folder.glob("*.md"), reverse=True):
            try:
                day = dt.date.fromisoformat(path.stem)
            except ValueError:
                continue
            if path.is_file() and path.stem == day.isoformat():
                return f"{REPORTS}/{path.name}"
    return None
