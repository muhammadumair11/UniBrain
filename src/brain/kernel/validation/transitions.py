"""Checking a status change against the transitions a type allows."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from brain.kernel.types import (
    TypeDef,
)
from brain.kernel.types.values import (
    _absent,
    _example,
)
from brain.kernel.validation.issues import (
    Issue,
    Severity,
)


def check_transition(
    typedef: TypeDef, current: str | None, target: str, fields: Mapping[str, Any]
) -> list[Issue]:
    """Is changing `status` from `current` to `target` allowed, with what it requires?"""
    if not typedef.stateful:
        return [
            Issue(
                Severity.ERROR,
                "not-stateful",
                "status",
                f"type '{typedef.name}' has no states",
                "remove 'status' from this note",
            )
        ]
    if target not in typedef.states:
        return [
            Issue(
                Severity.ERROR,
                "invalid-value",
                "status",
                f"'{target}' is not a state",
                f"use one of: {', '.join(typedef.states)}",
            )
        ]
    source = current if current is not None else typedef.initial
    if source == target:
        return []
    transition = typedef.transition(str(source), target)
    if transition is None:
        allowed = sorted({t.target for t in typedef.transitions if t.source in (source, "*")})
        return [
            Issue(
                Severity.ERROR,
                "invalid-transition",
                "status",
                f"'{source}' can't change directly to '{target}'",
                f"from '{source}' you can go to: {', '.join(allowed) or 'nowhere'}",
            )
        ]
    return [
        Issue(
            Severity.ERROR,
            "missing-field",
            name,
            f"moving to '{target}' needs '{name}'",
            f"add {name}: {_example(typedef.all_fields()[name])}",
        )
        for name in transition.requires
        if _absent(fields.get(name))
    ]
