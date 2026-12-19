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

from brain.kernel.types import MigrationStep, TypeDef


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
    if "type_version" in fields and (
        type(fields["type_version"]) is not int or fields["type_version"] < 1
    ):
        raise ValueError(
            "Invalid type_version. Restore the original positive integer before editing."
        )
    if start > typedef.version:
        raise ValueError(
            f"note uses version {start} of type '{typedef.name}', newer than the installed "
            f"version {typedef.version}; update the type files before editing this note"
        )
    remaining = [step for step in typedef.migrations if step.from_version >= start]
    if len(remaining) != typedef.version - start or any(
        (step.from_version, step.to_version) != (n, n + 1)
        for n, step in enumerate(remaining, start)
    ):
        raise ValueError(
            "Missing or out-of-order type migration. Restore a complete type definition."
        )
    result = dict(fields)
    changes: list[str] = []
    for step in typedef.migrations:
        if step.from_version < start:
            continue
        _apply_step(result, changes, step)
    if start < typedef.version:
        result["type_version"] = typedef.version
        changes.append(f"type_version {start} -> {typedef.version}")
    return MigrationResult(result, changes, start, typedef.version)


def _apply_step(result: dict[str, Any], changes: list[str], step: MigrationStep) -> None:
    """Apply one migration step to `result` in place, recording each change."""
    for old, new in step.rename.items():
        if old in result and new not in result:
            result[new] = result.pop(old)
            changes.append(f"renamed '{old}' to '{new}'")
        elif old in result:
            raise ValueError(f"Both {old} and {new} are present. Resolve the conflict first.")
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
                changes.append(f"changed '{name}' from {current!r} to {mapped!r}")
        elif name in result and current in mapping:
            result[name] = mapping[current]
            changes.append(f"changed '{name}' from {current!r} to {mapping[current]!r}")


def compatible(fields: Mapping[str, Any], typedef: TypeDef) -> MigrationResult:
    """Only advance versions if every stored fact remains untouched.

    Explicit migration recipes are useful for developers, but changing a value,
    removing a key or interpreting an old field needs a reviewed mapping.
    """
    start = note_version(fields)
    for step in typedef.migrations:
        if step.from_version >= start and (
            step.rename or step.drop or step.map_values or step.set_default
        ):
            raise ValueError(
                f"{typedef.name} v{step.from_version} needs a reviewed field conversion. "
                f"Preview with migrate versions {typedef.name} --convert. "
                "The original is unchanged."
            )
    return migrate(fields, typedef)
