"""The shared response contract."""

import datetime as dt
import json
import math
from collections.abc import Iterable, Mapping
from dataclasses import fields, is_dataclass
from enum import Enum
from typing import Any, TypedDict

from brain.kernel.validation import Issue, Severity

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


def _review_list(result: Envelope, limit: int, offset: int) -> Envelope:
    entries = result["data"]
    page: list[Any] = []
    notice = message(
        "review-page", "Proposal summaries only.", "Use review show ID before approval."
    )
    result = {**result, "data": page, "warnings": [notice, *result["warnings"]]}
    for item in entries:
        index = offset + len(page)
        notice["fix"] = (
            f"Continue review list with --offset {index}. Use review show ID before approval."
        )
        compact = {
            key: item[key] for key in ("id", "status", "op", "created", "change_id", "summary")
        }
        if not page and len(encode(result)) + 300 > limit:
            result["warnings"] = [notice]
        page.append(compact)
        if len(encode(result)) + 32 > limit:
            compact.pop("summary")
            if len(encode(result)) + 32 > limit:
                if index == offset:
                    compact.pop("op")
                    compact.pop("created")
                    continue
                page.pop()
                page[-1]["next_offset"] = index
                return result
    notice["fix"] = "Use review show ID before approval."
    return result


def _fit_review_header(result: Envelope, notice: Message, limit: int) -> None:
    meta = result["data"]
    view = meta["review"]
    if len(encode(result)) + 128 > limit:
        unknown = any(item["code"] == "unknown-field" for item in result["warnings"])
        result["warnings"] = [notice]
        if unknown:
            result["warnings"].append(
                message("unknown-field", "Unknown field.", "Check the schema.")
            )
        meta.pop("type", None)
        for key in ("session_id", "expires_at"):
            view["approval"].pop(key, None)
    if len(encode(result)) + 128 > limit and result["errors"]:
        result["errors"] = [
            message(result["errors"][0]["code"], "Request failed.", "Increase max_bytes.")
        ]
    if len(encode(result)) + 128 > limit:
        # Keep the approval identity and counts, even with unusually long metadata.
        for key in ("id", "target_version", "convert"):
            meta.pop(key, None)
        notice["fix"] = "Read all pages with review show ID."


def _fragment_row(result: Envelope, raw: str, fragment: int, limit: int) -> Envelope:
    """Split the encoded row only when even one complete row will not fit."""
    meta = result["data"]
    notice = result["warnings"][0]
    if fragment >= len(raw):
        return failure("invalid-offset", "Fragment outside row.", "Restart the row at fragment 0.")
    meta.update(fragment=fragment, next_fragment=len(raw), row_json="")
    low, high = 0, min(len(raw) - fragment, limit)
    while low < high:
        middle = (low + high + 1) // 2
        meta["row_json"] = raw[fragment : fragment + middle]
        if len(encode(result)) <= limit:
            low = middle
        else:
            high = middle - 1
    if not low:
        meta.pop("row_json")
        meta.pop("next_fragment")
        notice["fix"] = "Increase max_bytes to read this row."
        return result
    meta["row_json"] = raw[fragment : fragment + low]
    if fragment + low < len(raw):
        meta["next_fragment"] = fragment + low
        return result
    del meta["next_fragment"]
    meta["next_offset"] += 1
    return _end_page(result)


def _end_page(result: Envelope) -> Envelope:
    meta = result["data"]
    if meta["next_offset"] == meta["total_rows"]:
        del meta["next_offset"]
        meta["review_complete"] = not meta["offset"] and "fragment" not in meta
        result["warnings"][0]["fix"] = "End of review. Read all pages."
    return result


def _review_page(result: Envelope, limit: int, offset: int, fragment: int) -> Envelope:
    data = result["data"]
    review = data["review"]
    rows = review.get("rows", [])
    if offset >= len(rows) and (offset or fragment):
        return failure("invalid-offset", "Row outside review.", "Restart review show at offset 0.")
    approval = review.get("approval") or {}
    page: list[Any] = []
    view: dict[str, Any] = {
        "approval": {
            k: approval[k] for k in ("mode", "digest", "expires_at", "session_id") if k in approval
        },
        "rows": page,
    }
    meta: dict[str, Any] = {
        "proposal_id": data.get("proposal_id") or review.get("proposal_id") or data.get("id"),
        "status": review.get("status", data.get("status")),
        "review": view,
        "review_complete": False,
        "offset": offset,
        "total_rows": len(rows),
        **{
            k: data[k]
            for k in (
                "id",
                "total",
                "batch_size",
                "remaining",
                "blocked",
                "applied",
                "written",
                "changed",
                "resume_session",
            )
            if k in data and isinstance(data[k], (int, str, bool))
        },
    }
    for key in ("type", "target_version", "convert"):
        if key in data and "batch_size" in data:
            meta[key] = data[key]
    notice = message(
        "review-page",
        "Read every page before confirming.",
        "Use review show ID with next_offset and next_fragment as --offset and --fragment.",
    )
    result = {**result, "data": meta, "warnings": [notice, *result["warnings"]]}
    meta["next_offset"] = offset
    _fit_review_header(result, notice, limit)
    if not fragment:
        for row in rows[offset:]:
            page.append(row)
            if len(encode(result)) + 10 > limit:
                page.pop()
                break
            meta["next_offset"] += 1
    if not page and rows:
        # Persistence sorts keys. Offsets must address the same string after reload.
        raw = json.dumps(
            rows[offset], sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")
        )
        return _fragment_row(result, raw, fragment, limit)
    return _end_page(result)


def bounded(
    result: Envelope, max_bytes: int, *, command: str = "", offset: int = 0, fragment: int = 0
) -> Envelope:
    result = {**result, "data": json_value(result["data"])}
    data = result["data"]
    paging = command == "review show" and (offset or fragment)
    if len(encode(result)) <= max_bytes and not paging:
        return result
    if command == "review list" and isinstance(data, list):
        return _review_list(result, max_bytes, offset)
    if isinstance(data, dict) and isinstance(data.get("review"), dict) and data["review"]:
        return _review_page(result, max_bytes, offset, fragment)
    if len(encode(result)) <= max_bytes:
        return result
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
