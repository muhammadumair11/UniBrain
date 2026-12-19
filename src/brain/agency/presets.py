"""Named permission presets: Careful, Balanced and Hands-off.

A preset is only a bundle of the autonomy and delegation settings, so it adds no special code
path. Choosing one always becomes a configuration proposal that the owner decides in chat.

* Careful: review autonomy, and delegation level 3 for everything except create and append
  (level 5). Model records and every update, link, transition or delete ask in chat.
* Balanced: review autonomy. Memory records apply; model, agency and seat records, patterns,
  deletes and sensitivity changes ask.
* Hands-off: field autonomy. Memory and model records apply; agency and seat records,
  patterns, deletes and sensitivity changes still ask.

Roles, red lines, area delegation, safeguards, strict privacy and grants still apply on top.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from brain.agency import configuration, policy
from brain.history.changelog import FileChange
from brain.kernel import settings
from brain.kernel.io import fileio

Name = Literal["careful", "balanced", "hands_off"]
ALL_AREAS = "*"


class Preset(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")

    name: Name
    title: str
    summary: str
    autonomy: settings.Autonomy
    delegation: dict[str, int] = Field(default_factory=dict)


PRESETS: dict[str, Preset] = {
    preset.name: preset
    for preset in (
        Preset(
            name="careful",
            title="Careful",
            summary="The AI may create memory records and append to them; model records and "
            "every update, link, transition or delete ask in chat.",
            autonomy="review",
            delegation={"*": 3, "create": 5, "append": 5},
        ),
        Preset(
            name="balanced",
            title="Balanced",
            summary="Everyday memory records apply; goals, decisions and other model records ask.",
            autonomy="review",
        ),
        Preset(
            name="hands_off",
            title="Hands-off",
            summary="Memory and model records apply; the seat, agency, patterns, deletes and "
            "sensitivity changes still ask.",
            autonomy="field",
        ),
    )
}


def current(root: Path) -> str | None:
    """The preset the vault's settings match exactly, if any."""
    areas = policy.delegation(root)[1]
    for preset in PRESETS.values():
        if (
            settings.autonomy(root) == preset.autonomy
            and areas.get(ALL_AREAS, {}) == preset.delegation
        ):
            return preset.name
    return None


def describe(root: Path) -> dict[str, Any]:
    return {
        "current": current(root),
        "presets": [preset.model_dump() for preset in PRESETS.values()],
        "choose": "permissions preset NAME --reason 'Chosen in chat'",
    }


def changes(root: Path, name: str) -> list[FileChange]:
    """The exact settings files for a preset. Owner-named areas keep their own levels."""
    preset = PRESETS.get(name)
    if preset is None:
        raise ValueError(f"Choose one of {', '.join(PRESETS)}.")
    stored = {name: policy.settings(root, name) for name in ("autonomy", "delegation")}
    areas = {k: v for k, v in stored["delegation"].get("areas", {}).items() if k != ALL_AREAS}
    if preset.delegation:
        areas[ALL_AREAS] = dict(preset.delegation)
    wanted = {
        "autonomy": {**stored["autonomy"], "level": preset.autonomy},
        "delegation": {**stored["delegation"], "areas": areas},
    }
    files = []
    for setting, values in wanted.items():
        configuration.validate(setting, values)
        if values == stored[setting] and fileio.read_text(root, configuration.PATHS[setting]):
            continue
        path = configuration.PATHS[setting]
        text = json.dumps(values, ensure_ascii=False, indent=2) + "\n"
        files.append(FileChange(path, fileio.read_text(root, path), text))
    if not files:
        raise ValueError("The vault already uses this preset.")
    return files
