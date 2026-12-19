"""Progress through the onboarding recipe: which items are done, pending, or declined."""

from typing import Any

from brain.agency.policy import settings
from brain.agency.safeguards import FEATURES
from brain.attention.alignment import Hierarchy
from brain.index.store import Index
from brain.kernel.types import Registry
from brain.onboarding import cv, recipe
from brain.onboarding.choices import decisions
from brain.onboarding.recipe import Item, matches
from brain.secrets.store import SecretStoreError, encrypted_value

DECLINED = frozenset({"declined", "not-applicable"})
TRACK = "track"
FULL, QUICK = "full", "quick"
REVISIT = "revisit:"  # decision key prefix; value "open" or "closed"


def _stored_secret(index: Index, registry: Registry) -> bool:
    for entry in index.catalog(registry).notes():
        if entry.type != "secret" or entry.id is None:
            continue
        try:
            encrypted_value(index.root, entry.id)
        except SecretStoreError:
            continue
        return True
    return False


class _Answers:
    """Whether the vault already answers an item: a record, a file, a choice or a secret."""

    def __init__(self, index: Index, registry: Registry, selected: dict[str, Any]) -> None:
        self.root = index.root
        self.index = index
        self.registry = registry
        self.selected = selected
        self.graph = Hierarchy(index, registry, "onboarding")
        self.rows = list(self.graph.records.values())
        self.cv = cv.status(self.root)
        self.optional = settings(self.root, "self")

    def answered(self, item: Item) -> bool:
        template, rule = item.template, item.rule
        if template == "cv":
            return bool(self.cv["resolved"])
        if template == "preset":
            # Confirmed only while the settings matched a preset (onboarding_decide or approval).
            return self.selected.get(item.id) == "confirmed"
        if template == "file":
            done = (self.root / rule).is_file()
        elif template == "self setup":
            done = all(type(self.optional.get(feature)) is bool for feature in FEATURES)
        elif template == "secret":
            return _stored_secret(self.index, self.registry)
        else:
            return any(
                row["type"] == template and matches(row, rule, item.expected) for row in self.rows
            )
        return done and self.selected.get(item.id) == "confirmed"

    def row(self, item: Item, number: int, name: str, required: bool) -> dict[str, Any]:
        what = item.what
        if item.template == "cv" and self.cv.get("decision") == "awaiting-review":
            what = "Review the pending CV extraction before continuing"
        return {
            "id": item.id,
            "required": required,
            "part": number,
            "name": name,
            "what": what,
            "why": item.why,
            "template": item.template,
            "rule": item.rule,
            "expected": item.expected,
            "existing_records": [
                {"path": path, "title": row["title"]}
                for path, row in self.graph.records.items()
                if row["type"] == item.template
            ][:5],
        }


def _section_status(counts: dict[str, int]) -> str:
    if not counts["open"]:
        return "complete"
    return "in-progress" if counts["open"] < counts["total"] else "not-started"


def progress(index: Index, registry: Registry, *, configured: bool = True) -> dict[str, Any]:
    """Each item is answered, declined, left for later (quick track) or open.

    Open items block finishing. Declined and later items count as resolved; a section reopened
    with ``onboarding_revisit`` lists them under ``revisiting`` without locking the vault again.
    """
    root = index.root
    selected = decisions(root)
    answers = _Answers(index, registry, selected)
    loaded = recipe.load()
    required = loaded.required()
    track = QUICK if selected.get(TRACK) == QUICK else FULL
    finished = selected.get("finished") == "confirmed"
    pending: list[dict[str, Any]] = []
    revisiting: list[dict[str, Any]] = []
    later: list[str] = []
    sections: list[dict[str, Any]] = []
    for number, section in enumerate(loaded.sections, 1):
        reopened = selected.get(REVISIT + section.id) == "open"
        counts = dict.fromkeys(("total", "answered", "declined", "later", "open"), 0)
        counts["required_open"] = 0
        for item in section.items:
            counts["total"] += 1
            optional = item.id not in required
            if answers.answered(item):
                state = "answered"
            elif optional and selected.get(item.id) in DECLINED:
                state = "declined"
            elif optional and finished:
                state = "later"  # an item added after finishing never locks the vault again
            elif optional and track == QUICK and item.template != "cv":
                state = "later"  # the CV step is always asked first, on either track
            else:
                state = "open"
            counts[state] += 1
            row = answers.row(item, number, section.name, not optional)
            if state == "later":
                later.append(item.id)
            if state == "open":
                counts["required_open"] += not optional
                pending.append(row | {"section": section.id})
            elif state != "answered" and reopened:
                revisiting.append(row | {"section": section.id, "state": state})
        summary = {"id": section.id, "part": number, "name": section.name, **counts}
        summary |= {"status": _section_status(counts), "revisiting": reopened}
        sections.append(summary)
    total = sum(section["total"] for section in sections)
    complete = total - len(pending)
    return {
        "status": "complete" if not pending else "in-progress",
        "complete": complete,
        "total": total,
        "percent": round(100 * complete / total),
        "next": (pending[:3] if answers.cv["resolved"] else pending[:1]) or revisiting[:1],
        "pending": pending,
        "revisiting": revisiting,
        "later": later,
        "track": track,
        "sections": sections,
        "features": dict(loaded.features) if configured else {},
        "cv": cv.guidance(root),
    }


def open_items(state: dict[str, Any]) -> list[dict[str, Any]]:
    """Items a record may answer now: pending, then reopened, then those left for later."""
    rows = [*state["pending"], *state["revisiting"]]
    listed = {row["id"] for row in rows}
    for item in recipe.load().items():
        if item.id in state["later"] and item.id not in listed:
            rows.append(
                {
                    "id": item.id,
                    "required": False,
                    "template": item.template,
                    "rule": item.rule,
                    "expected": item.expected,
                }
            )
    return rows
