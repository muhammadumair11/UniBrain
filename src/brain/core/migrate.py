"""Bringing a note's fields up to the current version of its type.

When a type file changes its fields, it raises `version` and adds one migration step. A note
records the version it was written with in `type_version` (absent means version 1). This module
works on plain field dictionaries and never touches files: the write path applies the result
through surgical edits, logs it and can undo it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from brain.core.types import TypeDef


@dataclass(frozen=True)
class MigrationResult:
    fields: dict[str, Any]
    changes: list[str] = field(default_factory=list)
    from_version: int = 1
    to_version: int = 1

    @property
    def changed(self) -> bool:
        return bool(self.changes)


def note_version(fields: Mapping[str, Any]) -> int:
    value = fields.get("type_version")
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 1 else 1


def migrate(fields: Mapping[str, Any], typedef: TypeDef) -> MigrationResult:
    start = note_version(fields)
    if start > typedef.version:
        raise ValueError(
            f"note uses version {start} of type '{typedef.name}', newer than the installed "
            f"version {typedef.version}; update the type files before editing this note"
        )
    result = dict(fields)
    changes: list[str] = []
    for step in typedef.migrations:
        if step.from_version < start:
            continue
        for old, new in step.rename.items():
            if old in result and new not in result:
                result[new] = result.pop(old)
                changes.append(f"renamed '{old}' to '{new}'")
            elif old in result:
                changes.append(f"kept '{new}'; '{old}' also present and left for review")
        for name in step.drop:
            if name in result:
                del result[name]
                changes.append(f"removed '{name}'")
        for name, value in step.set_default.items():
            if result.get(name) is None:
                result[name] = value
                changes.append(f"set '{name}' to {value!r}")
        for name, mapping in step.map_values.items():
            current = result.get(name)
            if isinstance(current, list):
                mapped = [mapping.get(item, item) for item in current]
                if mapped != current:
                    result[name] = mapped
                    changes.append(f"updated values in '{name}'")
            elif current in mapping:
                result[name] = mapping[current]
                changes.append(f"changed '{name}' from {current!r} to {mapping[current]!r}")
    if start < typedef.version:
        result["type_version"] = typedef.version
        changes.append(f"type_version {start} -> {typedef.version}")
    return MigrationResult(result, changes, start, typedef.version)
