"""Edits to frontmatter fields: one field, a resolved prediction, or the revisit fields."""

from __future__ import annotations

import datetime as dt
from typing import Any

from brain.kernel.notes.note import FrontmatterError, Note
from brain.kernel.notes.record import (
    normalise_value,
)
from brain.kernel.notes.titlelinks import TitleLinks
from brain.kernel.types import ExtraFields, FieldSpec, Registry
from brain.kernel.validation import Issue, check_transition
from brain.write.edit.base import (
    ENGINE_OWNED,
    EditResult,
    _commit,
    _error,
    _fail,
    _load,
    _Loaded,
    _new_errors,
    _now,
    _touch,
)
from brain.write.unit import UnitOfWork


def update_field(  # noqa: PLR0913
    unit: UnitOfWork,
    registry: Registry,
    ref: str,
    name: str,
    value: Any,
    *,
    by: str,
    now: dt.datetime | None = None,
    op: str = "update_field",
) -> EditResult:
    """Set one field (`value=None` clears it). Status changes must follow the type's transitions."""
    moment = _now(now)
    if name in ENGINE_OWNED or name == "encrypted":
        return _fail(
            _error(
                "engine-field",
                name,
                f"'{name}' is managed by the engine",
                "it can't be changed with an edit",
            )
        )
    loaded, problem = _load(unit.index, registry, ref)
    if loaded is None:
        return _fail(problem) if problem else _fail()
    value = TitleLinks(loaded.catalog, loaded.path).value(value)
    typedef = loaded.typedef
    refusal = _refusal(loaded, name, value)
    if refusal is not None:
        return _fail(refusal)
    spec = typedef.all_fields().get(name)
    if spec is None and typedef.extra_fields is ExtraFields.FORBID:
        return _fail(
            _error(
                "unknown-field",
                name,
                f"'{name}' is not a field of '{typedef.name}'",
                f"use one of: {', '.join(typedef.fields)}",
            )
        )
    if spec is not None and value is not None:
        value = _normalised(spec, value)

    if unit.context.information_only and name != "status":
        previous = loaded.note.get(name)
        if previous == value:
            return EditResult(ok=True, path=loaded.path)
        if not _additive(previous, value):
            return _fail(
                _error(
                    "migration-conflict",
                    name,
                    "Migration cannot clear or replace existing facts.",
                    "Read the record, preserve list entries and report conflicting evidence.",
                )
            )
    return _apply_field(unit, loaded, name, value, by, op, moment)


def _apply_field(
    unit: UnitOfWork,
    loaded: _Loaded,
    name: str,
    value: Any,
    by: str,
    op: str,
    moment: dt.datetime,
) -> EditResult:
    typedef, registry = loaded.typedef, loaded.registry
    before = loaded.note.fields()
    note = Note.parse(loaded.text)
    try:
        changed = note.delete(name) if value is None else note.set(name, value)
    except FrontmatterError as exc:
        return _fail(
            _error("invalid-value", name, str(exc), "send a plain value (text, number, date, list)")
        )
    if not changed:
        return EditResult(ok=True, path=loaded.path)

    after = note.fields()
    if name == "status" and typedef.stateful:
        problems = check_transition(typedef, before.get("status"), str(value), after)
        if problems:
            return _fail(*problems)
    introduced = _new_errors(before, after, registry)
    if introduced:
        return _fail(*introduced)
    _touch(note, moment)
    details = {"field": name, "before": _jsonable(before.get(name)), "after": _jsonable(value)}
    if name == "status":
        op = "transition"
    return _commit(unit, loaded, note.render(), op=op, by=by, now=moment, details=details)


def _additive(previous: Any, value: Any) -> bool:
    if value is None or value == [] or (isinstance(value, str) and not value.strip()):
        return False
    if previous is None or previous == "" or previous == []:
        return True
    if isinstance(previous, list) and isinstance(value, list):
        return value[: len(previous)] == previous
    return False


def _refusal(loaded: _Loaded, name: str, value: Any) -> Issue | None:
    """Why this field can't be set with a plain field edit, if it can't."""
    typedef = loaded.typedef
    if typedef.strict_sections and name == "title" and "{title}" in typedef.filename:
        return _error(
            "use-rename",
            "title",
            "The title and filename are kept together.",
            "Use unibrain rename to change the title.",
        )
    if typedef.name == "prediction" and (
        name in {"outcome", "resolved_on"}
        or (name == "status" and value == "resolved")
        or (
            name in {"status", "probability", "statement"}
            and loaded.note.get("status") == "resolved"
        )
    ):
        return _error(
            "prediction-resolution",
            name,
            "Prediction resolution is recorded as one change.",
            "Use resolve for an open prediction. Use owner undo to correct a resolution.",
        )
    return None


def _normalised(spec: FieldSpec, value: Any) -> Any:
    if spec.list and isinstance(value, list):
        return [normalise_value(spec.kind, item) for item in value]
    return normalise_value(spec.kind, value)


def _jsonable(value: Any) -> Any:
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    return value


def resolve_prediction(
    unit: UnitOfWork,
    registry: Registry,
    ref: str,
    outcome: str,
    *,
    by: str,
    resolved_on: dt.date | None = None,
    now: dt.datetime | None = None,
) -> EditResult:
    loaded, problem = _load(unit.index, registry, ref)
    if loaded is None:
        return _fail(problem) if problem else _fail()
    if loaded.typedef.name != "prediction":
        return _fail(
            _error(
                "not-prediction",
                "type",
                "This record is not a prediction.",
                "Select a prediction with find --types prediction.",
            )
        )
    before = loaded.note.fields()
    if before.get("status") == "resolved":
        return _fail(
            _error(
                "already-resolved",
                "status",
                "This prediction is already resolved.",
                "Use owner undo if the previous resolution needs correcting.",
            )
        )
    moment = _now(now)
    day = resolved_on or moment.date()
    note = loaded.note
    note.set("outcome", outcome)
    note.set("resolved_on", day)
    note.set("status", "resolved")
    after = note.fields()
    problems = check_transition(loaded.typedef, before.get("status"), "resolved", after)
    problems += _new_errors(before, after, registry)
    if problems:
        return _fail(*problems)
    _touch(note, moment)
    return _commit(
        unit,
        loaded,
        note.render(),
        op="resolve",
        by=by,
        now=moment,
        details={"outcome": outcome, "resolved_on": day.isoformat()},
    )


# ---------------------------------------------------------------------------------- body


def revisit(
    unit: UnitOfWork, registry: Registry, ref: str, fields: dict[str, str], *, by: str
) -> EditResult:
    """Save the revisit fields together in one audited edit."""
    loaded, problem = _load(unit.index, registry, ref)
    if loaded is None:
        return _fail(problem) if problem else _fail()
    if not fields.keys() <= loaded.typedef.fields.keys():
        return _fail(
            _error(
                "not-learnable",
                "depth",
                "This record has no learning schedule.",
                "Choose a note with learning fields.",
            )
        )
    note = loaded.note
    before = note.fields()
    for key, value in fields.items():
        note.set(key, value)
    if before == note.fields():
        return EditResult(ok=True, path=loaded.path)
    problems = _new_errors(before, note.fields(), registry)
    if problems:
        return _fail(*problems)
    now = _now(None)
    _touch(note, now)
    return _commit(
        unit,
        loaded,
        note.render(),
        op="update_field",
        by=by,
        now=now,
        details={"field": "depth", **fields},
    )
