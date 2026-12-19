"""Validation results: stages, severities and issues."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Stage(Enum):
    INPUT = "input"
    STORED = "stored"


class Severity(Enum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class Issue:
    severity: Severity
    code: str
    field: str | None
    message: str
    fix: str

    def __str__(self) -> str:
        where = f"{self.field}: " if self.field else ""
        return f"{self.severity.value}: {where}{self.message}. Fix: {self.fix}"


def errors(issues: list[Issue]) -> list[Issue]:
    return [issue for issue in issues if issue.severity is Severity.ERROR]
