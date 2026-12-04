"""Owner settings that shape what an AI may do and see.

Both live in the seat. AI can propose privacy changes; only owner review applies them.
Autonomy still uses its direct owner flow.

`_brain/autonomy.yaml`:

    level: field      # field: AI writes to the field apply at once, logged and undoable
                      # review: AI writes to model-layer records wait for review

Vaults created with `unibrain create` start at `field`. A vault without the file keeps `review`,
so existing vaults change only when their owner opts in. At either level the seat, agency
records, patterns, deletes and sensitivity changes still wait for the owner.

`_brain/privacy.yaml`:

    profile: open     # open | standard | strict

`strict` is for professionals with duties to others: AI clients can never unlock confidential
notes, confidential notes are never embedded, AI changes to people always wait for the owner,
and sharing views is off. `standard` and `open` differ only in reminders (not enforced yet).
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from ruamel.yaml import YAML

AUTONOMY = "_brain/autonomy.yaml"
PRIVACY = "_brain/privacy.yaml"
Autonomy = Literal["field", "review"]
Privacy = Literal["open", "standard", "strict"]


class SettingsError(ValueError):
    pass


def _value(root: Path, name: str, key: str, allowed: tuple[str, ...], default: str) -> str:
    path = root / name
    if not path.is_file():
        return default
    data = YAML(typ="safe").load(path.read_text(encoding="utf-8")) or {}
    value = data.get(key, default) if isinstance(data, dict) else None
    if value not in allowed:
        raise SettingsError(f"{name}: {key} must be one of {', '.join(allowed)}.")
    return str(value)


def autonomy(root: Path) -> Autonomy:
    return (
        "field"
        if _value(root, AUTONOMY, "level", ("field", "review"), "review") == "field"
        else "review"
    )


def privacy(root: Path) -> Privacy:
    value = _value(root, PRIVACY, "profile", ("open", "standard", "strict"), "open")
    return "strict" if value == "strict" else "standard" if value == "standard" else "open"
