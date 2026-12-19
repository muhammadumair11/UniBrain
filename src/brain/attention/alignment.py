"""Goal hierarchy and explicit activity attribution."""

import datetime as dt
import json
from pathlib import Path
from typing import Any

from brain.history.changelog import read_log
from brain.index.store import Index
from brain.kernel.access.purpose import denied
from brain.kernel.access.visibility import LOCKED, Access, Visibility, visibility
from brain.kernel.notes.note import Note
from brain.kernel.types import Registry
from brain.kernel.validation import date_value


class Hierarchy:
    def __init__(
        self, index: Index, registry: Registry, purpose: str | None, access: Access = LOCKED
    ) -> None:
        self.records: dict[str, dict[str, Any]] = {}
        self.edges: dict[tuple[str, str], set[str]] = {}
        with index.connect(registry) as db:
            for row in db.execute(
                "SELECT path, id, title, type, status, sensitivity, frontmatter FROM notes"
            ):
                fields = json.loads(row["frontmatter"])
                if (
                    visibility(row["sensitivity"], access) is Visibility.FULL
                    and not fields.get("encrypted")
                    and not denied(fields.get("use_limits"), purpose)
                ):
                    self.records[row["path"]] = {
                        **fields,
                        "title": row["title"],
                        "id": row["id"],
                        "type": row["type"],
                        "status": row["status"],
                    }
            for row in db.execute("SELECT src, dst, field FROM links WHERE status = 'resolved'"):
                if row["src"] in self.records and row["dst"] in self.records:
                    self.edges.setdefault((row["src"], row["field"]), set()).add(row["dst"])

    def targets(self, path: str, field: str, kind: str) -> set[str]:
        return {
            target
            for target in self.edges.get((path, field), ())
            if self.records[target]["type"] == kind
        }

    def goals(self, path: str) -> set[str]:
        if self.records.get(path, {}).get("type") == "goal":
            return {path}
        goals = self.targets(path, "goal", "goal") | self.targets(path, "goals", "goal")
        for project in self.targets(path, "project", "project"):
            goals.update(self.targets(project, "goals", "goal"))
        return goals

    def values(self, goals: set[str]) -> set[str]:
        return {value for goal in goals for value in self.targets(goal, "values", "value")}

    def score(self, path: str) -> tuple[int, int]:
        goals = {goal for goal in self.goals(path) if self.records[goal]["status"] == "active"}
        return self._priority(goals), self._priority(self.values(goals))

    def _priority(self, paths: set[str]) -> int:
        priorities = [self.records[path].get("priority") for path in paths]
        return max((value for value in priorities if type(value) is int), default=0)


def _completions(root: Path) -> dict[str, dt.date]:
    dates: dict[str, dt.date] = {}
    for change in read_log(root):
        for item in change.files:
            after = Note.parse(item.after or "")
            if after.frontmatter_error or after.get("type") != "task":
                continue
            before = Note.parse(item.before or "")
            old = before.get("status") if not before.frontmatter_error else None
            if after.get("status") == "done" and old != "done" and change.op != "rename":
                key = after.get("id") or item.path
                if isinstance(key, str):
                    dates[key] = dt.datetime.fromisoformat(change.at).date()
    return dates


def report(
    index: Index,
    registry: Registry,
    *,
    start: dt.date,
    end: dt.date,
    purpose: str | None,
    access: Access,
) -> dict[str, Any]:
    root = index.root
    if end < start:
        raise ValueError("Alignment end must be on or after start.")
    hierarchy = Hierarchy(index, registry, purpose, access)
    completed = _completions(root)
    metrics = {
        path: {
            "path": path,
            "title": item["title"],
            "priority": item.get("priority"),
            "tasks": 0,
            "minutes": 0,
        }
        for path, item in hierarchy.records.items()
        if item["type"] in {"goal", "value"}
    }
    totals = {"tasks": 0, "minutes": 0}
    unlinked = {"tasks": 0, "minutes": 0}
    missing_duration = 0
    for path, item in hierarchy.records.items():
        if item["type"] == "task" and item["status"] == "done":
            on = date_value(item.get("completed_on")) or completed.get(item["id"] or path)
            if on is None or not start <= on <= end:
                continue
            metric, amount = "tasks", 1
        elif item["type"] == "event":
            on = date_value(item.get("date"))
            if on is None or not start <= on <= end:
                continue
            duration = item.get("duration_minutes")
            if type(duration) is not int or duration <= 0:
                missing_duration += 1
                continue
            metric, amount = "minutes", duration
        else:
            continue
        totals[metric] += amount
        goals = hierarchy.goals(path)
        if not goals:
            unlinked[metric] += amount
        for target in goals | hierarchy.values(goals):
            metrics[target][metric] += amount
    return {
        "start": start,
        "end": end,
        "totals": totals,
        "unlinked": unlinked,
        "events_without_duration": missing_duration,
        "goals": [
            item for path, item in metrics.items() if hierarchy.records[path]["type"] == "goal"
        ],
        "values": [
            item for path, item in metrics.items() if hierarchy.records[path]["type"] == "value"
        ],
    }
