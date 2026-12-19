"""Problems found while loading type files, and the error that reports them."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from brain.kernel.errors import BrainError


@dataclass(frozen=True)
class DefinitionProblem:
    file: str
    where: str  # dotted path inside the file, e.g. "fields.due.kind"
    message: str
    fix: str

    def __str__(self) -> str:
        return f"{self.file}: {self.where}: {self.message}. Fix: {self.fix}"


class TypeRegistryError(BrainError, ValueError):
    code = "type-registry"
    fix = "Correct the indicated definitions in the vault."

    def __init__(self, problems: Sequence[DefinitionProblem]) -> None:
        self.problems = list(problems)
        lines = "\n".join(f"  - {problem}" for problem in self.problems)
        super().__init__(f"{len(self.problems)} problem(s) in type files:\n{lines}")


# ---------------------------------------------------------------------------------- registry
