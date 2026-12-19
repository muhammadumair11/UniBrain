"""Turn one note file into index rows: fields, tags, aliases and typed links."""

from __future__ import annotations

import contextlib
import datetime as dt
import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from brain.index.store.schema import (
    MENTIONS,
    PROPERTY,
    SECRET_METADATA,
)
from brain.kernel.notes.ids import is_valid_id
from brain.kernel.notes.links import Link, body_links, property_links
from brain.kernel.notes.note import Note
from brain.kernel.types import Kind, Registry, Sensitivity, TypeDef
from brain.kernel.types.migrate import compatible
from brain.secrets.notes import ROUTING_FIELDS, is_encrypted


@dataclass
class _Extracted:
    note: dict[str, Any]
    tags: list[str]
    aliases: list[str]
    links: list[tuple[Any, ...]]
    body: str


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value.isoformat(timespec="minutes")
    if isinstance(value, dt.date):
        return value.isoformat()
    return str(value)


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        items: Iterable[Any] = value.replace(",", " ").split() if value.strip() else []
    elif isinstance(value, list | tuple):
        items = value
    else:
        return []
    return [str(item).strip() for item in items if item is not None and str(item).strip()]


def _aliases(value: Any) -> list[str]:
    """Obsidian aliases: a list, or one alias as text (commas are part of an alias)."""
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list | tuple):
        return sorted(
            {str(item).strip() for item in value if item is not None and str(item).strip()}
        )
    return []


def _sensitivity(fields: dict[str, Any], typedef: TypeDef | None) -> str:
    if fields.get("type") == "secret":
        return Sensitivity.SECRET.value
    value = fields.get("sensitivity")
    allowed = {s.value for s in Sensitivity}
    if isinstance(value, str) and value in allowed:
        return value
    return (typedef.sensitivity_default if typedef else Sensitivity.PERSONAL).value


def _relation_for(link: Link, typedef: TypeDef | None) -> str:
    if link.field is None:
        return MENTIONS
    spec = typedef.fields.get(link.field) if typedef else None
    if spec is not None and spec.kind is Kind.RELATION and spec.relation:
        return spec.relation
    return PROPERTY


def _extract(path: str, raw: bytes, registry: Registry) -> _Extracted:
    stem = path.rsplit("/", 1)[-1][:-3]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        row = _note_row(path, stem, {}, None, "file is not UTF-8 text", "")
        return _Extracted(row, [], [], [], "")
    note = Note.parse(text)
    problem = None if note.frontmatter_error is None else str(note.frontmatter_error)
    fields = {} if problem else note.fields()
    type_name = fields.get("type")
    typedef = registry[type_name] if isinstance(type_name, str) and type_name in registry else None
    body = note.body
    encrypted = is_encrypted(note)
    if encrypted:
        fields = {name: fields[name] for name in ROUTING_FIELDS if name in fields}
        fields.update(encrypted=True, sensitivity="confidential")
        body = ""
        problem = None
    elif _sensitivity(fields, typedef) == Sensitivity.SECRET.value:
        fields = {name: value for name, value in fields.items() if name in SECRET_METADATA}
        fields["sensitivity"] = Sensitivity.SECRET.value
        body = ""
    elif typedef and not problem:
        # Preserve stored facts on a blocked conversion. The check command explains it.
        with contextlib.suppress(ValueError):
            fields = compatible(fields, typedef).fields
    row = _note_row(path, stem, fields, typedef, problem, body)

    links: list[tuple[Any, ...]] = []
    found = [] if encrypted else [*property_links(fields), *body_links(body)]
    for seq, link in enumerate(found):
        if link.is_self_link:
            continue
        links.append(
            (
                path,
                seq,
                link.target,
                link.heading,
                "body" if link.field is None else "property",
                link.field,
                _relation_for(link, typedef),
                link.line,
                int(link.embed),
            )
        )
    tags = sorted({t.lstrip("#") for t in _strings(fields.get("tags")) if t.lstrip("#")})
    aliases = _aliases(fields.get("aliases"))
    return _Extracted(row, tags, aliases, links, body)


def _note_row(
    path: str,
    stem: str,
    fields: dict[str, Any],
    typedef: TypeDef | None,
    problem: str | None,
    body: str,
) -> dict[str, Any]:
    title = fields.get("title")
    raw_id = fields.get("id")
    raw_type = fields.get("type")
    return {
        "path": path,
        "id": str(raw_id) if is_valid_id(raw_id) else None,
        "type": raw_type if isinstance(raw_type, str) else None,
        "title": title.strip() if isinstance(title, str) and title.strip() else stem,
        "layer": typedef.layer.value if typedef else None,
        "sensitivity": _sensitivity(fields, typedef),
        "status": _text(fields.get("status")),
        "created": _text(fields.get("created")),
        "updated": _text(fields.get("updated")),
        "valid_from": _text(fields.get("valid_from")),
        "valid_to": _text(fields.get("valid_to")),
        "frontmatter": json.dumps(fields, default=_text, ensure_ascii=False, sort_keys=True),
        "problem": problem,
        "words": len(body.split()),
    }


# ------------------------------------------------------------------------------- database
