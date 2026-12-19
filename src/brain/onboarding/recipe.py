"""The onboarding recipe: sections and items read from ``recipe.yaml`` and checked once.

New items need only a line in the data file. An item's id (``template:rule[:expected]``) is
stored in owners' decision files, so ids must stay stable.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from brain.agency.safeguards import FEATURES

DATA = Path(__file__).with_name("recipe.yaml")


def item_id(template: str, rule: str, expected: str | None) -> str:
    return f"{template}:{rule}" + (f":{expected}" if expected is not None else "")


@dataclass(frozen=True)
class Item:
    what: str
    why: str
    template: str
    rule: str
    expected: str | None = None
    required: bool = False

    @property
    def id(self) -> str:
        return item_id(self.template, self.rule, self.expected)


@dataclass(frozen=True)
class Section:
    id: str
    name: str
    items: tuple[Item, ...]


@dataclass(frozen=True)
class Recipe:
    sections: tuple[Section, ...]
    features: dict[str, str]

    def items(self) -> list[Item]:
        return [item for section in self.sections for item in section.items]

    def required(self) -> frozenset[str]:
        return frozenset(item.id for item in self.items() if item.required)


def _fields(raw: Any, where: str, text: set[str], optional: dict[str, type]) -> dict[str, Any]:
    """Check one mapping strictly: known keys only, text where text belongs."""
    if not isinstance(raw, dict) or not text <= raw.keys() or raw.keys() - text - optional.keys():
        raise ValueError(f"Invalid onboarding recipe entry: {where}.")
    for key, value in raw.items():
        kind = optional.get(key, str)
        if not isinstance(value, kind) or (isinstance(value, str) and not value.strip()):
            raise ValueError(f"Invalid onboarding recipe value: {where}.{key}.")
    return raw


def parse(raw: Any) -> Recipe:
    """Build and check the recipe: unique ids, and every engine feature described in order."""
    top = _fields(raw, "recipe", set(), {"sections": list, "features": dict})
    sections = []
    for number, entry in enumerate(top.get("sections", []), 1):
        data = _fields(entry, f"section {number}", {"id", "name"}, {"items": list})
        items = tuple(
            Item(
                **_fields(
                    item,
                    f"{data['id']} item",
                    {"what", "why", "template", "rule"},
                    {"expected": str, "required": bool},
                )
            )
            for item in data.get("items", [])
        )
        sections.append(Section(data["id"], data["name"], items))
    recipe = Recipe(tuple(sections), dict(top.get("features", {})))
    ids = [section.id for section in recipe.sections]
    keys = [item.id for item in recipe.items()]
    if not keys or len(set(ids)) != len(ids) or len(set(keys)) != len(keys):
        raise ValueError("Onboarding recipe ids must be unique.")
    if tuple(recipe.features) != tuple(FEATURES) or not all(
        isinstance(text, str) for text in recipe.features.values()
    ):
        raise ValueError("Onboarding recipe features must describe every feature in order.")
    return recipe


@cache
def load() -> Recipe:
    """The recipe, read and checked on first use."""
    from brain.kernel.blocks.yaml_text import read_yaml

    return parse(read_yaml(DATA))


def matches(fields: dict[str, Any], rule: str, expected: str | None) -> bool:
    name, *required = rule.split("+")
    value = fields.get(name)
    if not value or not all(fields.get(key) for key in required):
        return False
    if isinstance(value, list):
        return expected is None or expected in value
    return expected is None or value == expected


def guide() -> str:
    recipe = load()
    lines = [
        "# Getting started",
        "",
        "Normal UniBrain operations stay locked until onboarding is complete.",
        "Resolve every item with a record or an explicit owner decision where permitted.",
        "Never put passwords in chat; credential storage is optional and can be declined.",
        "Use `unibrain onboarding` to check progress.",
        "First share a CV (or explicitly skip). Supported facts follow the shared autonomy policy.",
        "Then answer only missing items and personal choices, one question at a time.",
        "",
    ]
    for number, section in enumerate(recipe.sections, 1):
        lines.extend((f"## {number}. {section.name}", ""))
        for item in section.items:
            check = f"`{item.rule}`" + (
                f" equals or includes `{item.expected}`" if item.expected else " is recorded"
            )
            lines.append(
                f"- **{item.what}**. {item.why} Use `{item.template}`. Complete when {check}."
            )
        lines.append("")
    lines.extend(
        (
            "## Optional self-understanding features",
            "",
            "Use `unibrain self setup FEATURE --enable` or `--disable` for each choice.",
            "",
        )
    )
    lines.extend(f"- `{feature}`. {text}" for feature, text in recipe.features.items())
    return "\n".join(lines) + "\n"
