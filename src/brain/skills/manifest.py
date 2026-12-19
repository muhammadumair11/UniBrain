"""A skill's ``unibrain.yaml``: what it may do and how requests reach it.

``tools`` (commands it calls), ``writes`` (record types), ``outbound`` and ``risk`` describe what
the skill may do. ``triggers`` route requests to it: each is a case-insensitive pattern with a
rank, and lower ranks come first when several skills match. ``yields_to`` names skills it gives
way to when every one of its matches sits inside one of theirs. So a new skill needs no engine
code: its manifest carries its routing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ruamel.yaml.error import YAMLError

from brain.kernel.blocks.yaml_text import read_yaml

FILE = "unibrain.yaml"
LEGACY_FILE = "brain.yaml"
NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_PATTERN = 600
MAX_TRIGGERS = 12
KNOWN = frozenset(
    {"id", "tools", "writes", "outbound", "risk", "wave", "family", "triggers", "yields_to"}
)


@dataclass(frozen=True)
class Trigger:
    rank: int
    pattern: re.Pattern[str]


@dataclass(frozen=True)
class Manifest:
    data: dict[str, Any]
    triggers: tuple[Trigger, ...]
    yields_to: frozenset[str]


def path(folder: Path) -> Path:
    main = folder / FILE
    return folder / LEGACY_FILE if not main.is_file() and (folder / LEGACY_FILE).is_file() else main


def read(folder: Path) -> tuple[Manifest, list[str], list[str]]:
    """The manifest, its problems (block the skill) and warnings (need the owner's eye)."""
    file = path(folder)
    problems: list[str] = []
    warnings: list[str] = []
    try:
        data = read_yaml(file) if file.is_file() else None
    except YAMLError:
        problems.append(f"{file.name} has invalid YAML")
        data = {}
    if not isinstance(data, dict):
        problems.append(f"{file.name} is missing or not a mapping")
        data = {}
    unknown = sorted(set(data) - KNOWN)
    if unknown:
        warnings.append(f"{file.name} has unknown keys: {', '.join(unknown)}")
    triggers = _triggers(data.get("triggers", []), file.name, problems)
    yields = data.get("yields_to", [])
    if not isinstance(yields, list) or not all(
        isinstance(item, str) and NAME.match(item) for item in yields
    ):
        problems.append(f"{file.name} yields_to must be a list of skill names")
        yields = []
    return Manifest(data, triggers, frozenset(yields)), problems, warnings


def _triggers(raw: Any, name: str, problems: list[str]) -> tuple[Trigger, ...]:
    if not isinstance(raw, list) or len(raw) > MAX_TRIGGERS:
        problems.append(f"{name} triggers must be a list of at most {MAX_TRIGGERS}")
        return ()
    found = []
    for entry in raw:
        rank = entry.get("rank") if isinstance(entry, dict) else None
        pattern = entry.get("pattern") if isinstance(entry, dict) else None
        if (
            not isinstance(rank, int)
            or isinstance(rank, bool)
            or not 1 <= rank <= 99_999
            or not isinstance(pattern, str)
            or not pattern.strip()
            or len(pattern) > MAX_PATTERN
        ):
            problems.append(
                f"{name} triggers need a rank (1 to 99,999) and a pattern of at most "
                f"{MAX_PATTERN} characters"
            )
            continue
        try:
            found.append(Trigger(rank, re.compile(pattern, re.IGNORECASE)))
        except re.error as exc:
            problems.append(f"{name} trigger pattern does not compile: {exc}")
    return tuple(found)
