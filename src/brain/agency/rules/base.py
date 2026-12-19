"""Shared shape of the write-policy rules: a name, an order and a plain-language summary."""

from __future__ import annotations

from typing import ClassVar

from brain.agency.rules.context import Call, Change
from brain.kernel.policy import Decision


class Rule:
    name: ClassVar[str]
    order: ClassVar[int]
    summary: ClassVar[str]

    def explain(self) -> str:
        return self.summary

    def refuse(self, reason: str) -> Decision:
        return Decision("refuse", reason, self.name)

    def review(self, reason: str | None = None, level: int | None = None) -> Decision:
        return Decision("review", reason or self.summary, self.name, level)

    def apply(self, reason: str | None = None, level: int | None = None) -> Decision:
        return Decision("apply", reason or self.summary, self.name, level)


class CallRule(Rule):
    """Judges the whole call once, before or after its changes."""

    def evaluate(self, call: Call) -> Decision | None:
        raise NotImplementedError


class ChangeRule(Rule):
    """Judges one file change of the call."""

    def evaluate(self, call: Call, change: Change) -> Decision | None:
        raise NotImplementedError
