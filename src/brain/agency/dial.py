"""The dial: focus or explore, and how hard the critic pushes.

The owner sets it in `_brain/dial.yaml`, part of the seat (AI changes wait for owner review):

    mode: balanced        # focus | balanced | explore
    critic: blunt         # gentle | blunt | brutal
    disagree: important   # always | important | asked

`mode` changes what `context` walks: focus stays close to the question, explore travels further
and leans on meaning. A skill cannot change a model's temperature in most clients; the dial
changes what the AI is shown and asked to do.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from brain.index.rulebook import Rulebook

FILE = "_brain/dial.yaml"
MODES = {
    "focus": {"restart": 0.6, "max_hops": 2, "meaning": 0.4},
    "balanced": {"restart": 0.5, "max_hops": 3, "meaning": 1.0},
    "explore": {"restart": 0.3, "max_hops": 4, "meaning": 1.6},
}
CRITIC = ("gentle", "blunt", "brutal")
DISAGREE = ("always", "important", "asked")


@dataclass(frozen=True)
class Dial:
    mode: str = "balanced"
    critic: str = "blunt"
    disagree: str = "important"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self) | {"walk": MODES[self.mode]}


class DialError(ValueError):
    pass


def load(root: Path) -> Dial:
    path = root / FILE
    if not path.is_file():
        return Dial()
    data = YAML(typ="safe").load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise DialError(f"{FILE} must be a mapping of mode, critic and disagree.")
    dial = Dial(**{k: str(v) for k, v in data.items() if k in ("mode", "critic", "disagree")})
    if dial.mode not in MODES or dial.critic not in CRITIC or dial.disagree not in DISAGREE:
        raise DialError(
            f"{FILE}: mode is {'/'.join(MODES)}, critic {'/'.join(CRITIC)}, "
            f"disagree {'/'.join(DISAGREE)}."
        )
    return dial


def save(root: Path, dial: Dial) -> None:
    path = root / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"mode: {dial.mode}\ncritic: {dial.critic}\ndisagree: {dial.disagree}\n", encoding="utf-8"
    )


def apply(book: Rulebook, dial: Dial) -> Rulebook:
    setting = MODES[dial.mode]
    return replace(
        book,
        restart=float(setting["restart"]),
        max_hops=int(setting["max_hops"]),
        meaning_weight=book.meaning_weight * float(setting["meaning"]),
    )
