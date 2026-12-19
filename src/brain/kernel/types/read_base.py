"""Shared helpers for reading one type file: allowed keys, problems, enums, templates."""

from __future__ import annotations

import difflib
from collections.abc import Mapping, Sequence
from enum import Enum
from pathlib import Path
from typing import Any

from brain.kernel.types.model import (
    _PLACEHOLDER,
    FILENAME_PLACEHOLDERS,
)
from brain.kernel.types.problems import (
    DefinitionProblem,
)

_TOP_KEYS = {
    "type",
    "version",
    "layer",
    "description",
    "folder",
    "filename",
    "sensitivity_default",
    "singleton",
    "seat",
    "extra_fields",
    "fields",
    "states",
    "initial",
    "transitions",
    "sections",
    "strict_sections",
    "policy",
    "migrations",
}
_FIELD_KEYS = {
    "kind",
    "required",
    "list",
    "description",
    "values",
    "min",
    "max",
    "max_length",
    "pattern",
    "min_items",
    "max_items",
    "relation",
    "targets",
    "default",
}
_STEP_KEYS = {"from", "to", "rename", "drop", "set_default", "map_values"}


def did_you_mean(word: str, options: Sequence[str] | set[str]) -> str:
    close = difflib.get_close_matches(word, sorted(options), n=1)
    return f"did you mean '{close[0]}'?" if close else f"allowed: {', '.join(sorted(options))}"


class ReaderBase:
    def __init__(self, path: Path, raw: dict[str, Any], problems: list[DefinitionProblem]):
        self.path, self.raw, self.problems = path, raw, problems
        self.ok = True

    def problem(self, where: str, message: str, fix: str) -> None:
        self.ok = False
        self.problems.append(DefinitionProblem(self.path.name, where, message, fix))

    def unknown_keys(self, where: str, data: Mapping[str, Any], allowed: set[str]) -> None:
        for key in data:
            if key not in allowed:
                prefix = f"{where}." if where else ""
                self.problem(
                    f"{prefix}{key}", f"unknown key '{key}'", did_you_mean(str(key), allowed)
                )

    def enum(self, where: str, value: Any, enum: type[Enum], default: Enum | None = None) -> Any:
        if value is None and default is not None:
            return default
        options = [member.value for member in enum]
        if value not in options:
            self.problem(where, f"'{value}' is not allowed", f"use one of: {', '.join(options)}")
            return default if default is not None else next(iter(enum))
        return enum(value)

    def check_template_string(self, where: str, value: Any) -> None:
        if not isinstance(value, str) or not value.strip():
            if where == "filename":
                self.problem(where, "filename must be text", "for example 'filename: \"{title}\"'")
            return
        for placeholder in _PLACEHOLDER.findall(value):
            if placeholder not in FILENAME_PLACEHOLDERS:
                self.problem(
                    where,
                    f"unknown placeholder {{{placeholder}}}",
                    did_you_mean(placeholder, set(FILENAME_PLACEHOLDERS)),
                )
        if "/" in value and where == "filename":
            self.problem(where, "filename may not contain '/'", "put folders in 'folder'")
