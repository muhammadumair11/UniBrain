"""The shared response contract."""

import datetime as dt
import json
import math
from collections.abc import Iterable, Mapping
from dataclasses import fields, is_dataclass
from enum import Enum
from typing import Any, TypedDict

from brain.core.validate import Issue, Severity

DEFAULT_BYTES = 24_000
MAX_BYTES = 256_000


class Message(TypedDict):
    code: str
    message: str
    fix: str
    field: str | None


class Envelope(TypedDict):
    ok: bool
    data: Any
    warnings: list[Message]
    errors: list[Message]
    change_id: str | None


def message(code: str, text: str, fix: str, field: str | None = None) -> Message:
    return {"code": code, "message": text, "fix": fix, "field": field}


def response(
    data: Any = None,
    *,
    issues: Iterable[Issue] = (),
    warnings: Iterable[Message] = (),
    errors: Iterable[Message] = (),
    change_id: str | None = None,
) -> Envelope:
    warning_list, error_list = list(warnings), list(errors)
    for issue in issues:
        target = error_list if issue.severity is Severity.ERROR else warning_list
        target.append(message(issue.code, issue.message, issue.fix, issue.field))
    return {
        "ok": not error_list,
        "data": data,
        "warnings": warning_list,
        "errors": error_list,
        "change_id": change_id,
    }


def failure(code: str, text: str, fix: str, field: str | None = None) -> Envelope:
    return response(errors=[message(code, text, fix, field)])


def json_value(value: Any) -> Any:
    if isinstance(value, Enum):
        return json_value(value.value)
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted((json_value(item) for item in value), key=str)
    if is_dataclass(value) and not isinstance(value, type):
        return {item.name: json_value(getattr(value, item.name)) for item in fields(value)}
    return value


def encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def _shrink(value: Any, allowance: int) -> Any:
    if len(encode(value)) <= allowance:
        return value
    if isinstance(value, str):
        low, high = 0, len(value)
        while low < high:
            middle = (low + high + 1) // 2
            if len(encode(value[:middle] + "…")) <= allowance:
                low = middle
            else:
                high = middle - 1
        return value[:low] + "…" if allowance >= 8 else ""
    if isinstance(value, list):
        kept: list[Any] = []
        remaining = allowance - 2
        for item in value:
            size = len(encode(item)) + bool(kept)
            if size > remaining:
                break
            kept.append(item)
            remaining -= size
        return kept
    if isinstance(value, dict):
        remaining = allowance - 2
        kept_fields: dict[Any, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            key_size = len(encode(key)) + 1 + bool(kept_fields)
            if remaining < key_size + 4:
                break
            share = (remaining - key_size) // (len(value) - index)
            part = _shrink(item, max(share, 4))
            size = key_size + len(encode(part))
            if size <= remaining:
                kept_fields[key] = part
                remaining -= size
        return kept_fields
    return None


def bounded(result: Envelope, max_bytes: int) -> Envelope:
    result = {**result, "data": json_value(result["data"])}
    if len(encode(result)) <= max_bytes:
        return result
    data = result["data"]
    # Never return a partial proposal table that could be mistaken for a full review.
    if isinstance(data, dict) and data.get("review"):
        proposal_id = data.get("proposal_id") or data.get("id")
        return response(
            {"proposal_id": proposal_id, "review_complete": False},
            errors=[
                message(
                    "review-too-large",
                    "The complete proposal exceeds the response limit.",
                    "Use review show with a higher max_bytes or the owner's review window. "
                    "Any created proposal remains pending; do not resubmit it blindly.",
                )
            ],
            change_id=result["change_id"],
        )
    warning = message(
        "output-truncated",
        f"Response exceeded {max_bytes} bytes.",
        "Increase max_bytes or narrow the request using depth, section, type, limit or budget.",
    )
    data = result["data"]
    result = {**result, "data": None, "warnings": [warning, *result["warnings"]]}
    if len(encode(result)) > max_bytes:
        errors = result["errors"]
        result["errors"] = (
            [
                message(
                    "omitted-errors",
                    f"{len(errors)} errors exceeded the output limit.",
                    "Increase max_bytes or narrow the command's input.",
                )
            ]
            if errors
            else []
        )
        result["warnings"] = [warning]
    room = max_bytes - len(encode(result)) + 4
    result["data"] = _shrink(data, room)
    return result
