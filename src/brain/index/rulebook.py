"""The rulebook: the numbers that decide how `context` ranks notes.

A vault may keep its own copy in ``_brain/rules/weights.yaml``; otherwise the engine's built-in
default is used (the same file the vault template ships). Loading is strict, in the style of
the type registry: every problem in the file is reported, each with its field and a fix, and a
broken rulebook is never half-applied.

The ``status`` says how far the numbers can be trusted, and travels with every context bundle:
``placeholder`` (sensible numbers), ``literature`` (structure from published research, numbers
judged) or ``evidence-backed`` (numbers measured on the owner's own questions).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib import resources
from math import isfinite
from pathlib import Path
from typing import Any

from ruamel.yaml.error import YAMLError

from brain.kernel.blocks.yaml_text import load_yaml
from brain.kernel.errors import BrainError
from brain.kernel.io import fileio

RULEBOOK_FILE = "_brain/rules/weights.yaml"
STATUSES = ("placeholder", "literature", "evidence-backed")
DEFAULT_RELATION = "default"


@dataclass(frozen=True)
class Direction:
    forward: float
    backward: float


@dataclass(frozen=True)
class Rulebook:
    version: str
    status: str
    restart: float
    max_hops: int
    iterations: int
    tolerance: float
    keyword_hits: int
    named_weight: float
    recency_weight: float
    recency_decay: float
    budget_tokens: int
    min_share: float
    excerpt_chars: int
    relations: dict[str, Direction]
    sources: tuple[str, ...] = ()
    origin: str = "built-in"
    activation_half_life_days: float = 90.0
    activation_weight: float = 0.0  # 0 is off; 0.2 lets unused notes fade by up to 20 %
    meaning_hits: int = 8  # notes found by meaning that also start the walk
    meaning_weight: float = 0.8  # their starting weight, relative to the best keyword match
    meaning_min_score: float = 0.15  # cosine similarity below this is ignored

    def weight(self, relation: str, *, forward: bool) -> float:
        found = self.relations.get(relation) or self.relations[DEFAULT_RELATION]
        return found.forward if forward else found.backward


@dataclass(frozen=True)
class RuleProblem:
    field: str
    message: str
    fix: str

    def __str__(self) -> str:
        return f"{self.field}: {self.message} (fix: {self.fix})"


class RulebookError(BrainError, ValueError):
    code = "rulebook"
    fix = "Correct the indicated definitions in the vault."

    def __init__(self, origin: str, problems: list[RuleProblem]) -> None:
        self.origin = origin
        self.problems = problems
        listed = "; ".join(str(p) for p in problems)
        super().__init__(f"the rulebook {origin} has {len(problems)} problem(s): {listed}")


@dataclass
class _Reader:
    raw: dict[str, Any]
    problems: list[RuleProblem] = field(default_factory=list)

    def section(self, name: str) -> dict[str, Any]:
        value = self.raw.get(name)
        if not isinstance(value, dict):
            self.problems.append(
                RuleProblem(
                    name,
                    "missing or not a mapping",
                    f"add a '{name}:' section like the built-in one",
                )
            )
            return {}
        return value

    def number(  # noqa: PLR0913
        self,
        where: dict[str, Any],
        path: str,
        key: str,
        low: float,
        high: float,
        *,
        integer: bool = False,
        open_low: bool = False,
        open_high: bool = False,
    ) -> float:
        value = where.get(key)
        name = f"{path}.{key}"
        kind = "a whole number" if integer else "a number"
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not isfinite(value)
            or (integer and not isinstance(value, int))
        ):
            self.problems.append(RuleProblem(name, f"must be {kind}", f"set {name} to {kind}"))
            return low
        too_low = value <= low if open_low else value < low
        too_high = value >= high if open_high else value > high
        if too_low or too_high:
            left, right = "(" if open_low else "[", ")" if open_high else "]"
            self.problems.append(
                RuleProblem(
                    name,
                    f"{value} is outside {left}{low}, {high}{right}",
                    f"choose a value in {left}{low}, {high}{right}",
                )
            )
        return float(value)


def parse(raw: Any, origin: str) -> Rulebook:
    """Check and convert a loaded YAML mapping. Raises RulebookError listing every problem."""
    if not isinstance(raw, dict):
        raise RulebookError(
            origin, [RuleProblem("(file)", "is not a mapping", "start from the built-in rulebook")]
        )
    r = _Reader(raw)
    version = raw.get("version")
    if not isinstance(version, str) or not version.strip():
        r.problems.append(RuleProblem("version", 'must be text, like "0.5"', 'add version: "0.5"'))
    status = raw.get("status")
    if status not in STATUSES:
        r.problems.append(
            RuleProblem(
                "status",
                f"must be one of {', '.join(STATUSES)}",
                "use status: placeholder while experimenting",
            )
        )
    walk, seeds, recency, budget = (r.section(n) for n in ("walk", "seeds", "recency", "budget"))
    restart = r.number(walk, "walk", "restart", 0, 1, open_low=True, open_high=True)
    max_hops = r.number(walk, "walk", "max_hops", 1, 10, integer=True)
    iterations = r.number(walk, "walk", "iterations", 1, 1000, integer=True)
    tolerance = r.number(walk, "walk", "tolerance", 0, 1, open_low=True)
    keyword_hits = r.number(seeds, "seeds", "keyword_hits", 0, 100, integer=True)
    named_weight = r.number(seeds, "seeds", "named_weight", 0, 100, open_low=True)
    recency_weight = r.number(recency, "recency", "weight", 0, 10)
    recency_decay = r.number(recency, "recency", "decay", 0, 5)
    tokens = r.number(budget, "budget", "tokens", 100, 200_000, integer=True)
    min_share = r.number(budget, "budget", "min_share", 0, 1, open_high=True)
    excerpt = r.number(budget, "budget", "excerpt_chars", 0, 20_000, integer=True)
    activation = r.section("activation") if "activation" in raw else {"half_life_days": 90}
    half_life = r.number(activation, "activation", "half_life_days", 1, 3650)
    activation_weight = (
        r.number(activation, "activation", "weight", 0, 1) if "weight" in activation else 0.0
    )
    meaning = (
        r.section("meaning") if "meaning" in raw else {"hits": 8, "weight": 0.8, "min_score": 0.15}
    )
    meaning_hits = r.number(meaning, "meaning", "hits", 0, 100, integer=True)
    meaning_weight = r.number(meaning, "meaning", "weight", 0, 10)
    meaning_min = r.number(meaning, "meaning", "min_score", 0, 1)

    relations: dict[str, Direction] = {}
    raw_relations = r.section("relations")
    for name, spec in raw_relations.items():
        path = f"relations.{name}"
        if not isinstance(spec, dict):
            r.problems.append(
                RuleProblem(
                    path,
                    "must have forward and backward weights",
                    f"write {name}: {{forward: 0.5, backward: 0.3}}",
                )
            )
            continue
        extra = set(spec) - {"forward", "backward"}
        if extra:
            r.problems.append(
                RuleProblem(
                    path,
                    f"unknown key(s) {', '.join(sorted(extra))}",
                    "keep only forward and backward",
                )
            )
        relations[str(name)] = Direction(
            r.number(spec, path, "forward", 0, 1), r.number(spec, path, "backward", 0, 1)
        )
    if raw_relations and DEFAULT_RELATION not in relations:
        r.problems.append(
            RuleProblem(
                "relations.default", "is missing", "add default: {forward: 0.4, backward: 0.2}"
            )
        )
    sources = raw.get("sources", [])
    if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
        r.problems.append(
            RuleProblem("sources", "must be a list of citations", "list them as text")
        )
        sources = []
    if r.problems:
        raise RulebookError(origin, r.problems)
    return Rulebook(
        version=str(version),
        status=str(status),
        restart=restart,
        max_hops=int(max_hops),
        iterations=int(iterations),
        tolerance=tolerance,
        keyword_hits=int(keyword_hits),
        named_weight=named_weight,
        recency_weight=recency_weight,
        recency_decay=recency_decay,
        budget_tokens=int(tokens),
        min_share=min_share,
        excerpt_chars=int(excerpt),
        relations=relations,
        sources=tuple(sources),
        origin=origin,
        activation_half_life_days=half_life,
        activation_weight=activation_weight,
        meaning_hits=int(meaning_hits),
        meaning_weight=meaning_weight,
        meaning_min_score=meaning_min,
    )


def _yaml(text: str, origin: str) -> Any:
    try:
        return load_yaml(text)
    except YAMLError as exc:
        raise RulebookError(
            origin,
            [
                RuleProblem(
                    "(file)",
                    f"is not valid YAML: {exc}",
                    "fix the YAML, or delete the file to use the built-in rulebook",
                )
            ],
        ) from exc


def default_text() -> str:
    return resources.files("brain.index").joinpath("weights_default.yaml").read_text("utf-8")


def built_in() -> Rulebook:
    return parse(_yaml(default_text(), "built-in"), "built-in")


def load(root: Path) -> Rulebook:
    """The vault's rulebook if it has one, otherwise the built-in default."""
    text = fileio.read_text(root, RULEBOOK_FILE)
    if text is None:
        return built_in()
    return parse(_yaml(text, RULEBOOK_FILE), RULEBOOK_FILE)
