"""Checking a single field value against its spec, with an example and a fix for each kind.

It lives beside the field model so reading a type can check its own defaults.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable, Mapping
from typing import Any

from brain.kernel.types.model import FieldSpec, Kind

_WHOLE_LINK = re.compile(r"^\[\[[^\[\]\n]+\]\]$")
_URL = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*://\S+|mailto:\S+@\S+)$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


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


def _check_text(spec: FieldSpec, value: Any) -> str | None:
    if not isinstance(value, str):
        return f"must be text, found {type(value).__name__} {value!r}"
    if spec.max_length is not None and len(value) > spec.max_length:
        return f"is {len(value)} characters; at most {spec.max_length} allowed"
    if spec.pattern is not None and not re.search(spec.pattern, value):
        return f"{value!r} does not have the expected form"
    return None


def _check_number(spec: FieldSpec, value: Any) -> str | None:
    kind = spec.kind
    allowed = (int,) if kind is Kind.INTEGER else (int, float)
    if isinstance(value, bool) or not isinstance(value, allowed):
        noun = "a whole number" if kind is Kind.INTEGER else "a number"
        return f"must be {noun}, found {value!r}"
    if spec.minimum is not None and value < spec.minimum:
        return f"{value} is below the minimum {spec.minimum:g}"
    if spec.maximum is not None and value > spec.maximum:
        return f"{value} is above the maximum {spec.maximum:g}"
    return None


def _check_boolean(spec: FieldSpec, value: Any) -> str | None:
    if not isinstance(value, bool):
        return f"must be true or false, found {value!r}"
    return None


def _check_date(spec: FieldSpec, value: Any) -> str | None:
    if isinstance(value, dt.datetime):
        return "must be a date without a time"
    if not isinstance(value, dt.date) and not _is_iso_date(value):
        return f"must be a date (YYYY-MM-DD), found {value!r}"
    return None


def _check_datetime(spec: FieldSpec, value: Any) -> str | None:
    if not isinstance(value, dt.date) and not _is_iso_datetime(value):
        return f"must be a date or date and time, found {value!r}"
    return None


def _check_enum(spec: FieldSpec, value: Any) -> str | None:
    if value not in spec.values:
        return f"{value!r} is not one of the allowed values"
    return None


def _check_relation(spec: FieldSpec, value: Any) -> str | None:
    if not isinstance(value, str) or not _WHOLE_LINK.match(value.strip()):
        return f"must be a link to a note, found {value!r}"
    return None


def _check_url(spec: FieldSpec, value: Any) -> str | None:
    if not isinstance(value, str) or not _URL.match(value):
        return f"must be a web address, found {value!r}"
    return None


def _check_map(spec: FieldSpec, value: Any) -> str | None:
    if not isinstance(value, Mapping):
        return f"must be a set of key: value pairs, found {value!r}"
    return None


_SCALAR_CHECKS: dict[Kind, Callable[[FieldSpec, Any], str | None]] = {
    Kind.TEXT: _check_text,
    Kind.INTEGER: _check_number,
    Kind.NUMBER: _check_number,
    Kind.BOOLEAN: _check_boolean,
    Kind.DATE: _check_date,
    Kind.DATETIME: _check_datetime,
    Kind.ENUM: _check_enum,
    Kind.RELATION: _check_relation,
    Kind.URL: _check_url,
    Kind.MAP: _check_map,
}


def _check_scalar(spec: FieldSpec, value: Any) -> str | None:
    """Return a problem description, or None if the value is fine."""
    check = _SCALAR_CHECKS.get(spec.kind)
    return None if check is None else check(spec, value)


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
