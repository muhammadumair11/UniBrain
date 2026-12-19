"""Checks on a new note's input before the engine completes it.

Used by `brain.write.create`: reading and validating the input, the starting title and status,
and the one-note limit of singleton types.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from brain.kernel.notes.catalog import Catalog
from brain.kernel.notes.record import ENGINE_FIELDS, Record, RecordError, from_input, normalise
from brain.kernel.types import Registry, TypeDef
from brain.kernel.types.templates import title_required
from brain.kernel.validation import Issue, Severity, Stage, check_transition, errors, validate


def _error(code: str, field_name: str | None, message: str, fix: str) -> Issue:
    return Issue(Severity.ERROR, code, field_name, message, fix)


def checked_record(
    content: Mapping[str, Any] | str,
    registry: Registry,
    *,
    source: str,
    note_key: bytes | None,
) -> tuple[Record, TypeDef, bool] | list[Issue]:
    """Read, normalise and validate the input; the record, its type and whether it is encrypted."""
    try:
        record = from_input(content)
    except RecordError as exc:
        return [
            _error(
                "unreadable-input",
                None,
                str(exc),
                "send a filled template from 'unibrain template <type>', or JSON",
            )
        ]

    forged = [name for name in ENGINE_FIELDS if name in record.fields]
    if forged:
        return [
            _error(
                "engine-field",
                name,
                f"'{name}' is set by the engine",
                f"remove '{name}' from the input",
            )
            for name in forged
        ]

    issues = validate(record.fields, registry, stage=Stage.INPUT)
    if errors(issues):
        return issues
    typedef = registry[str(record.type_name)]
    encrypted = record.fields.get("encrypted") is True
    if encrypted and (
        source != "owner"
        or note_key is None
        or typedef.name == "secret"
        or record.fields.get("sensitivity", "confidential") != "confidential"
    ):
        return [
            _error(
                "encrypted-note",
                "encrypted",
                "Encrypted notes require an unlocked owner and confidential sensitivity.",
                "Use unlock for a new confidential note, or secret add for a secret.",
            )
        ]
    if encrypted:
        record.fields["sensitivity"] = "confidential"
    record = normalise(record, typedef)
    for name, spec in typedef.fields.items():  # type defaults, the same for every input form
        if spec.default is not None and name not in record.fields:
            record.fields[name] = spec.default
    issues = validate(record.fields, registry, stage=Stage.INPUT)
    if errors(issues):
        return issues
    problems = start_problems(record, typedef)
    if problems:
        return problems
    return record, typedef, encrypted


def start_problems(record: Record, typedef: TypeDef) -> list[Issue]:
    """A title where the file name needs one, and a reachable starting status."""
    if title_required(typedef) and not isinstance(record.fields.get("title"), str):
        return [
            _error(
                "missing-field",
                "title",
                "this type names notes after their title",
                "add a short title, e.g. title: Pin library versions",
            )
        ]
    status = record.fields.get("status")
    if typedef.stateful and status is not None and status != typedef.initial:
        return check_transition(typedef, typedef.initial, str(status), record.fields)
    return []


def singleton_problem(catalog: Catalog, typedef: TypeDef) -> Issue | None:
    if not typedef.singleton:
        return None
    existing = [e.path for e in catalog.notes() if e.type == typedef.name]
    if not existing:
        return None
    return _error(
        "singleton-exists",
        "type",
        f"there is already a {typedef.name} note: {existing[0]}",
        "update that note instead of creating another",
    )
