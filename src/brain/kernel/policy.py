"""Generic policy-rule building blocks: a decision, a rule shape and two ways to combine rules.

Concrete rules live in the domain package that owns the concept (``brain.agency.rules``). The
kernel only knows how decisions combine:

* ``first_match`` asks rules in order and keeps the first answer (routing a record type).
* ``strictest`` asks every rule and keeps the strictest answer: refuse beats review beats apply.
  The first refusal in rule order wins, so its reason is the one reported.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, ClassVar, Literal, Protocol

Action = Literal["apply", "review", "refuse"]
OWNER = "owner"


def is_ai(actor: str) -> bool:
    """AI clients act as ``ai:<name>``; the owner and imports are trusted writers."""
    return actor.startswith("ai:")


def is_trusted(actor: str) -> bool:
    """The owner and imports apply without routing; validation and red lines still run."""
    return actor == OWNER or actor.startswith("import:")


@dataclass(frozen=True)
class Decision:
    action: Action
    reason: str
    rule: str = ""
    level: int | None = None

    @property
    def refuse(self) -> bool:
        return self.action == "refuse"

    @property
    def review(self) -> bool:
        return self.action == "review"


class PolicyRule(Protocol):
    """One small, independent check. ``explain`` says in plain words what it decides."""

    name: ClassVar[str]
    order: ClassVar[int]

    def explain(self) -> str: ...


def ordered[R: PolicyRule](rules: Iterable[R]) -> tuple[R, ...]:
    return tuple(sorted(rules, key=lambda rule: rule.order))


def first_match[R: PolicyRule](
    rules: Iterable[R], ask: Callable[[R], Decision | None]
) -> Decision | None:
    for rule in rules:
        if (decision := ask(rule)) is not None:
            return decision
    return None


def strictest[R: PolicyRule](
    rules: Iterable[R], ask: Callable[[R], Decision | None]
) -> list[Decision]:
    """Every decision in rule order, stopping at the first refusal."""
    found: list[Decision] = []
    for rule in rules:
        decision = ask(rule)
        if decision is None:
            continue
        found.append(decision)
        if decision.refuse:
            break
    return found


def describe(rules: Iterable[Any]) -> list[dict[str, Any]]:
    return [{"order": r.order, "rule": r.name, "explains": r.explain()} for r in rules]
