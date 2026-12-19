"""Resumable multi-step work: steps that probe what is true, and a flow that reports on them.

A step never decides it is finished by remembering it. Its probe reads the current state, and
``verify`` judges those facts, so a flow resumes correctly after an interruption, a crash or a new
session: whatever is already true is ``done``. Steps whose earlier steps are not done are
``blocked``; the rest say themselves whether they are ``ready`` or need a choice or the owner.

The flow knows nothing about setup. Setup is its first user; maintenance and recovery follow.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol


class State(StrEnum):
    DONE = "done"
    READY = "ready"
    NEEDS_CHOICE = "needs-choice"
    NEEDS_OWNER = "needs-owner"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class Assessment:
    """Where an unfinished step stands, in plain language, with the action that moves it on."""

    state: State
    detail: str
    action: str | None = None


class Step[E](Protocol):
    @property
    def id(self) -> str: ...

    @property
    def title(self) -> str: ...

    @property
    def requires(self) -> tuple[str, ...]:
        """Steps, listed earlier in the flow, that must be done before this one can move."""
        ...

    def probe(self, env: E) -> dict[str, Any]:
        """Read what is true now. Never changes anything."""
        ...

    def verify(self, facts: Mapping[str, Any]) -> bool:
        """Whether the facts show the step finished."""
        ...

    def assess(self, facts: Mapping[str, Any], choices: Mapping[str, Any]) -> Assessment:
        """Where the step stands when it is not finished and nothing before it is missing."""
        ...


@dataclass(frozen=True)
class StepReport:
    id: str
    title: str
    state: State
    detail: str
    action: str | None
    facts: Mapping[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "state": self.state.value,
            "detail": self.detail,
            "action": self.action,
            "facts": dict(self.facts),
        }


@dataclass(frozen=True)
class Report:
    steps: tuple[StepReport, ...]

    @property
    def complete(self) -> bool:
        return all(step.state is State.DONE for step in self.steps)

    @property
    def next(self) -> StepReport | None:
        """The first unfinished step with an action: one that can move, or one to repair."""
        return next((s for s in self.steps if s.state is not State.DONE and s.action), None)

    def as_dict(self) -> dict[str, Any]:
        upcoming = self.next
        return {
            "complete": self.complete,
            "next_step": upcoming.id if upcoming else None,
            "next_action": upcoming.action if upcoming else None,
            "steps": [step.as_dict() for step in self.steps],
        }


# Probe failures that mean "cannot tell right now", reported on the step instead of raised.
PROBE_ERRORS = (OSError, ValueError, KeyError, TypeError)


@dataclass(frozen=True)
class Flow[E]:
    """An ordered list of steps; each may require only steps listed before it."""

    steps: tuple[Step[E], ...]
    repair: str | None = None
    """The action offered when a step cannot be checked at all, such as damaged settings."""
    defer_probes: frozenset[str] = frozenset()
    """Expensive probes that must wait for their prerequisites."""

    def __post_init__(self) -> None:
        seen: set[str] = set()
        for step in self.steps:
            if step.id in seen:
                raise ValueError(f"Duplicate step id {step.id!r}.")
            missing = [r for r in step.requires if r not in seen]
            if missing:
                raise ValueError(f"Step {step.id!r} requires later or unknown steps: {missing}.")
            seen.add(step.id)

    def report(self, env: E, choices: Mapping[str, Mapping[str, Any]] | None = None) -> Report:
        choices = choices or {}
        rows: list[StepReport] = []
        for step in self.steps:
            rows.append(self._one(step, env, choices.get(step.id, {}), rows))
        return Report(tuple(rows))

    def _one(
        self, step: Step[E], env: E, choice: Mapping[str, Any], earlier: list[StepReport]
    ) -> StepReport:
        def row(
            state: State, detail: str, action: str | None, facts: Mapping[str, Any]
        ) -> StepReport:
            return StepReport(step.id, step.title, state, detail, action, facts)

        waiting = [r.title for r in earlier if r.id in step.requires and r.state is not State.DONE]
        if waiting and step.id in self.defer_probes:
            return row(State.BLOCKED, "Waiting for: " + ", ".join(waiting) + ".", None, {})
        try:
            facts = step.probe(env)
        except PROBE_ERRORS as exc:
            return row(State.BLOCKED, f"Could not check this step: {exc}", self.repair, {})
        if step.verify(facts):
            return row(State.DONE, "Done.", None, facts)
        if waiting:
            return row(State.BLOCKED, "Waiting for: " + ", ".join(waiting) + ".", None, facts)
        assessment = step.assess(facts, choice)
        if assessment.state is State.DONE:
            raise ValueError(f"Step {step.id!r} may only be done when its facts verify.")
        return row(assessment.state, assessment.detail, assessment.action, facts)
