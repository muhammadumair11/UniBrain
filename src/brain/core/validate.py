"""Checking a note's fields against its type.

`validate` returns a list of issues and never raises for bad input. Every issue says what is
wrong **and how to fix it**, in words a person or a small AI model can act on.

Two stages:

* ``Stage.INPUT``: fields an AI or a person hands to the engine for a new note. The engine adds
  ``id``, ``type_version``, ``created`` and the initial ``status`` itself, so those may
  be missing.
* ``Stage.STORED``: a note already in the vault. Everything required must be there.

Empty Obsidian properties (``key:`` with nothing after it) count as absent, not as errors.
Fields the type doesn't declare are reported as warnings by default, because the owner may add
their own properties in Obsidian; a type can choose ``extra_fields: forbid``.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any

from brain.core.ids import is_valid_id
from brain.core.types import (
    META_KEYS,
    REQUIRED_WHEN_STORED,
    USE_LIMIT_KEYS,
    ExtraFields,
    FieldSpec,
    Kind,
    Registry,
    TypeDef,
    did_you_mean,
)

_WHOLE_LINK = re.compile(r"^\[\[[^\[\]\n]+\]\]$")
_URL = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*://\S+|mailto:\S+@\S+)$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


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


def _absent(value: Any) -> bool:
    return value is None or (isinstance(value, list | str) and len(value) == 0)


# ---------------------------------------------------------------------------------- values


def _example(spec: FieldSpec) -> str:
    examples = {
        Kind.TEXT: "some text",
        Kind.INTEGER: "3",
        Kind.NUMBER: "0.75",
        Kind.BOOLEAN: "true",
        Kind.DATE: "2026-11-27",
        Kind.DATETIME: "2026-11-27T14:30",
        Kind.ENUM: spec.values[0] if spec.values else "a value",
        Kind.RELATION: '"[[Note title]]"',
        Kind.URL: "https://example.org",
        Kind.MAP: "{key: value}",
    }
    single = examples[spec.kind]
    return f"[{single}]" if spec.list else single


def _check_scalar(spec: FieldSpec, value: Any) -> str | None:
    """Return a problem description, or None if the value is fine."""
    kind = spec.kind
    if kind is Kind.TEXT:
        if not isinstance(value, str):
            return f"must be text, found {type(value).__name__} {value!r}"
        if spec.max_length is not None and len(value) > spec.max_length:
            return f"is {len(value)} characters; at most {spec.max_length} allowed"
        if spec.pattern is not None and not re.search(spec.pattern, value):
            return f"{value!r} does not have the expected form"
    elif kind in (Kind.INTEGER, Kind.NUMBER):
        allowed = (int,) if kind is Kind.INTEGER else (int, float)
        if isinstance(value, bool) or not isinstance(value, allowed):
            noun = "a whole number" if kind is Kind.INTEGER else "a number"
            return f"must be {noun}, found {value!r}"
        if spec.minimum is not None and value < spec.minimum:
            return f"{value} is below the minimum {spec.minimum:g}"
        if spec.maximum is not None and value > spec.maximum:
            return f"{value} is above the maximum {spec.maximum:g}"
    elif kind is Kind.BOOLEAN:
        if not isinstance(value, bool):
            return f"must be true or false, found {value!r}"
    elif kind is Kind.DATE:
        if isinstance(value, dt.datetime):
            return "must be a date without a time"
        if not isinstance(value, dt.date) and not _is_iso_date(value):
            return f"must be a date (YYYY-MM-DD), found {value!r}"
    elif kind is Kind.DATETIME:
        if not isinstance(value, dt.date) and not _is_iso_datetime(value):
            return f"must be a date or date and time, found {value!r}"
    elif kind is Kind.ENUM:
        if value not in spec.values:
            return f"{value!r} is not one of the allowed values"
    elif kind is Kind.RELATION:
        if not isinstance(value, str) or not _WHOLE_LINK.match(value.strip()):
            return f"must be a link to a note, found {value!r}"
    elif kind is Kind.URL:
        if not isinstance(value, str) or not _URL.match(value):
            return f"must be a web address, found {value!r}"
    elif kind is Kind.MAP and not isinstance(value, Mapping):
        return f"must be a set of key: value pairs, found {value!r}"
    return None


def _is_iso_date(value: Any) -> bool:
    if not isinstance(value, str) or not _ISO_DATE.match(value):
        return False
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_iso_datetime(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def check_value(spec: FieldSpec, value: Any) -> list[str]:
    """Problems with one value for a field, as short descriptions (empty list: fine)."""
    if spec.list:
        if not isinstance(value, list):
            return [f"must be a list, found {value!r}"]
        problems = []
        if spec.min_items is not None and len(value) < spec.min_items:
            problems.append(f"has {len(value)} item(s); at least {spec.min_items} needed")
        if spec.max_items is not None and len(value) > spec.max_items:
            problems.append(f"has {len(value)} items; at most {spec.max_items} allowed")
        for index, item in enumerate(value):
            problem = _check_scalar(spec, item)
            if problem is not None:
                problems.append(f"item {index + 1} {problem}")
        return problems
    if isinstance(value, list):
        return [f"must be a single value, not a list ({value!r})"]
    problem = _check_scalar(spec, value)
    return [] if problem is None else [problem]


def _fix_for(spec: FieldSpec) -> str:
    if spec.kind is Kind.ENUM:
        values = ", ".join(spec.values)
        return f"use {'a list of ' if spec.list else ''}one of: {values}"
    if spec.kind in (Kind.INTEGER, Kind.NUMBER) and (
        spec.minimum is not None or spec.maximum is not None
    ):
        low = "-∞" if spec.minimum is None else f"{spec.minimum:g}"
        high = "∞" if spec.maximum is None else f"{spec.maximum:g}"
        return f"use a value from {low} to {high}, for example {spec.name}: {_example(spec)}"
    if spec.list and (spec.min_items is not None or spec.max_items is not None):
        if spec.max_items is None:
            count = f"at least {spec.min_items}"
        elif spec.min_items is None:
            count = f"at most {spec.max_items}"
        else:
            count = f"between {spec.min_items} and {spec.max_items}"
        return f"give {count} items, for example {spec.name}: {_example(spec)}"
    if spec.kind is Kind.TEXT and spec.pattern is not None and spec.description:
        # Lower only the first letter: the rest may show an exact format such as YYYY-MM-DD.
        return spec.description[:1].lower() + spec.description[1:]
    if spec.kind is Kind.TEXT and spec.max_length is not None:
        return f"shorten it to {spec.max_length} characters or fewer"
    return f"write it like {spec.name}: {_example(spec)}"


# ---------------------------------------------------------------------------------- notes


def validate(
    fields: Mapping[str, Any], registry: Registry, *, stage: Stage = Stage.STORED
) -> list[Issue]:
    issues: list[Issue] = []
    type_name = fields.get("type")
    if _absent(type_name):
        return [
            Issue(
                Severity.ERROR,
                "missing-type",
                "type",
                "the note has no type",
                f"add 'type:' with one of: {', '.join(registry.names())}",
            )
        ]
    if not isinstance(type_name, str) or type_name not in registry:
        return [
            Issue(
                Severity.ERROR,
                "unknown-type",
                "type",
                f"type {type_name!r} does not exist",
                did_you_mean(str(type_name), set(registry.names())),
            )
        ]
    typedef = registry[type_name]
    declared = typedef.all_fields()

    if stage is Stage.STORED:
        for name in REQUIRED_WHEN_STORED:
            if _absent(fields.get(name)):
                fix = (
                    (
                        "the engine adds it when it writes a note; for a note made by hand, run "
                        "'unibrain check --fix ids'"
                    )
                    if name == "id"
                    else f"add {name}: {_example(declared[name])}"
                )
                issues.append(
                    Issue(Severity.ERROR, "missing-field", name, f"'{name}' is missing", fix)
                )
        if typedef.stateful and _absent(fields.get("status")):
            issues.append(
                Issue(
                    Severity.ERROR,
                    "missing-field",
                    "status",
                    "'status' is missing",
                    f"add status: {typedef.initial}",
                )
            )

    note_id = fields.get("id")
    if not _absent(note_id) and not is_valid_id(note_id):
        issues.append(
            Issue(
                Severity.ERROR,
                "invalid-id",
                "id",
                f"id {note_id!r} is not a valid ID",
                "remove it and let the engine assign one ('unibrain check --fix ids')",
            )
        )

    for name, spec in declared.items():
        value = fields.get(name)
        if _absent(value):
            if spec.required:
                issues.append(
                    Issue(
                        Severity.ERROR,
                        "missing-field",
                        name,
                        f"'{name}' is required",
                        f"add {name}: {_example(spec)}"
                        + (f" ({spec.description})" if spec.description else ""),
                    )
                )
            continue
        if name in ("id", "type"):
            continue
        for problem in check_value(spec, value):
            issues.append(
                Issue(Severity.ERROR, "invalid-value", name, f"'{name}' {problem}", _fix_for(spec))
            )

    issues += _check_structured(fields)
    issues += _check_order(fields)
    issues += _check_extra(fields, typedef, declared)
    return sorted(issues, key=lambda issue: (issue.severity.value, issue.field or "", issue.code))


def _check_structured(fields: Mapping[str, Any]) -> list[Issue]:
    issues: list[Issue] = []
    meta = fields.get("meta")
    if isinstance(meta, Mapping):
        for key in meta:
            if key not in META_KEYS:
                issues.append(
                    Issue(
                        Severity.ERROR,
                        "invalid-value",
                        "meta",
                        f"meta has unknown key '{key}'",
                        f"use only: {', '.join(META_KEYS)}",
                    )
                )
        confidence = meta.get("confidence")
        if confidence is not None and (
            isinstance(confidence, bool)
            or not isinstance(confidence, int | float)
            or not 0 <= confidence <= 1
        ):
            issues.append(
                Issue(
                    Severity.ERROR,
                    "invalid-value",
                    "meta",
                    "meta.confidence must be 0 to 1",
                    "write it as a fraction, for example confidence: 0.6",
                )
            )
        energy = meta.get("energy")
        if energy is not None and (
            isinstance(energy, bool) or not isinstance(energy, int) or not 1 <= energy <= 5
        ):
            issues.append(
                Issue(
                    Severity.ERROR,
                    "invalid-value",
                    "meta",
                    "meta.energy must be 1 to 5",
                    "use a whole number from 1 (drained) to 5 (energised)",
                )
            )
    limits = fields.get("use_limits")
    if isinstance(limits, Mapping):
        for key, value in limits.items():
            if key not in USE_LIMIT_KEYS:
                issues.append(
                    Issue(
                        Severity.ERROR,
                        "invalid-value",
                        "use_limits",
                        f"use_limits has unknown key '{key}'",
                        f"use only: {', '.join(USE_LIMIT_KEYS)}",
                    )
                )
            elif not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                issues.append(
                    Issue(
                        Severity.ERROR,
                        "invalid-value",
                        "use_limits",
                        f"use_limits.{key} must be a list of purposes",
                        f"for example {key}: [career-filtering]",
                    )
                )
    return issues


def date_value(value: Any) -> dt.date | None:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, str):
        try:
            return dt.datetime.fromisoformat(value.replace("Z", "+00:00")).date()
        except ValueError:
            return None
    return None


def valid_on(fields: Mapping[str, Any], on: dt.date) -> bool:
    """Validity starts on valid_from and ends immediately before valid_to."""
    start, end = date_value(fields.get("valid_from")), date_value(fields.get("valid_to"))
    return (start is None or start <= on) and (end is None or on < end)


def _check_order(fields: Mapping[str, Any]) -> list[Issue]:
    issues = []
    for earlier, later, severity in (
        ("valid_from", "valid_to", Severity.ERROR),
        ("created", "updated", Severity.WARNING),
    ):
        start, end = date_value(fields.get(earlier)), date_value(fields.get(later))
        if start is not None and end is not None and end < start:
            issues.append(
                Issue(
                    severity,
                    "date-order",
                    later,
                    f"'{later}' ({end}) is before '{earlier}' ({start})",
                    f"check both dates; {later} should be on or after {earlier}",
                )
            )
    return issues


def _check_extra(
    fields: Mapping[str, Any], typedef: TypeDef, declared: Mapping[str, FieldSpec]
) -> list[Issue]:
    if typedef.extra_fields is ExtraFields.ALLOW:
        return []
    severity = Severity.ERROR if typedef.extra_fields is ExtraFields.FORBID else Severity.WARNING
    issues = []
    for name in fields:
        if name not in declared:
            hint = did_you_mean(str(name), set(typedef.fields))
            fix = (
                f"{hint} If this is your own property, it's fine to keep"
                if severity is Severity.WARNING
                else f"remove it; {hint}"
            )
            issues.append(
                Issue(
                    severity,
                    "unknown-field",
                    str(name),
                    f"'{name}' is not a field of type '{typedef.name}'",
                    fix,
                )
            )
    return issues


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
