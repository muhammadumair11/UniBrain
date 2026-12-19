"""Templates generated from types: what an AI fills in.

Templates are **generated, never hand-written**, so a type and its template can't disagree.
Two forms, both describing the same input:

* a **Markdown template**: frontmatter with one line per field and a guidance comment, then
  the type's sections. Easy for small models and readable for people;
* a **JSON Schema** (draft 2020-12) for clients that prefer structured input.

Fields the engine sets itself (`id`, `created`, `source`, …) are not in either form.
"""

from __future__ import annotations

import re
from typing import Any

from brain.kernel.notes.record import ENGINE_FIELDS, OBSIDIAN_DATETIME
from brain.kernel.types import UNIVERSAL_FIELDS, FieldSpec, Kind, TypeDef

JSON_SCHEMA_DRAFT = "https://json-schema.org/draft/2020-12/schema"
_WIKILINK_PATTERN = r"^\[\[[^\[\]\n]+\]\]$"
_ISO_DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"
_DATETIME_PATTERN = r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?$"

# Universal fields offered in templates (the rest are set by the engine or are advanced).
TEMPLATE_UNIVERSAL = ("title", "summary_hint", "sensitivity", "tags")


def title_required(typedef: TypeDef) -> bool:
    return "{title}" in typedef.filename or "{title}" in typedef.folder


def _template_fields(typedef: TypeDef) -> list[FieldSpec]:
    universal = [UNIVERSAL_FIELDS[name] for name in TEMPLATE_UNIVERSAL]
    return universal + list(typedef.fields.values())


def _kind_hint(spec: FieldSpec) -> str:
    """What a single value of this field looks like, in words."""
    kind = spec.kind
    if kind is Kind.ENUM:
        return f"one of: {', '.join(spec.values)}"
    if kind is Kind.RELATION:
        targets = "any note" if "*" in spec.targets else " or ".join(spec.targets)
        return f'link to {targets}, e.g. "[[Note name]]"'
    if kind is Kind.DATE:
        return "date, e.g. 2026-11-27"
    if kind is Kind.DATETIME:
        return "date and time, e.g. 2026-11-27T14:30"
    if kind is Kind.INTEGER or kind is Kind.NUMBER:
        noun = "whole number" if kind is Kind.INTEGER else "number"
        bounds = ""
        if spec.minimum is not None and spec.maximum is not None:
            bounds = f" from {spec.minimum:g} to {spec.maximum:g}"
        return noun + bounds
    if kind is Kind.BOOLEAN:
        return "true or false"
    if kind is Kind.URL:
        return "web address"
    if kind is Kind.MAP:
        return "key: value pairs"
    return "text"


def _hint(spec: FieldSpec, typedef: TypeDef) -> str:
    kind = spec.kind
    what = _kind_hint(spec)
    if spec.list:
        what = f"list of {what}" if kind is not Kind.RELATION else f"list; each a {what}"
        if spec.min_items:
            what += f"; at least {spec.min_items}"
        if spec.max_items:
            what += f"; at most {spec.max_items}"
    required = spec.required or (spec.name == "title" and title_required(typedef))
    parts = (["required"] if required else []) + [what]
    if spec.description:
        parts.append(spec.description)
    return " - ".join(parts)


def _yaml_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str) and re.fullmatch(r"[\w .-]+", value) and value.strip() == value:
        return value
    return repr(value) if not isinstance(value, str) else f'"{value}"'


def markdown_template(typedef: TypeDef) -> str:
    """The Markdown form: fill the values, leave unknown lines empty, write the sections."""
    lines = [
        "---",
        f"# {typedef.description}",
        "# Fill in what you know; leave a line empty if you don't. The engine sets id, created",
        "# and source itself. Text after '#' is guidance and is ignored.",
        f"type: {typedef.name}",
    ]
    if typedef.name == "arising":
        lines.insert(
            2, "# Try witness language: A thought arose that ... or A feeling of ... arose."
        )
    if typedef.strict_sections:
        lines.insert(2, "# Keep all prose under the declared headings.")
    entries: list[tuple[str, str]] = []
    for spec in _template_fields(typedef):
        value = "" if spec.default is None else " " + _yaml_scalar(spec.default)
        entries.append((f"{spec.name}:{value}", _hint(spec, typedef)))
    width = max(len(left) for left, _ in entries) + 2
    lines += [f"{left.ljust(width)}# {hint}" for left, hint in entries]
    lines.append("---")
    body = ["", *[f"## {name}\n" for name in typedef.sections]]
    return "\n".join(lines) + "\n" + "\n".join(body)


def _text_item(spec: FieldSpec) -> dict[str, Any]:
    item: dict[str, Any] = {"type": "string"}
    if spec.max_length is not None:
        item["maxLength"] = spec.max_length
    if spec.pattern is not None:
        item["pattern"] = spec.pattern
    return item


def _item_schema(spec: FieldSpec) -> dict[str, Any]:
    """The schema of a single value of this field."""
    kind = spec.kind
    item: dict[str, Any]
    if kind is Kind.TEXT:
        item = _text_item(spec)
    elif kind is Kind.INTEGER or kind is Kind.NUMBER:
        item = {"type": "integer" if kind is Kind.INTEGER else "number"}
        if spec.minimum is not None:
            item["minimum"] = spec.minimum
        if spec.maximum is not None:
            item["maximum"] = spec.maximum
    elif kind is Kind.BOOLEAN:
        item = {"type": "boolean"}
    elif kind is Kind.DATE:
        item = {"type": "string", "pattern": _ISO_DATE_PATTERN, "format": "date"}
    elif kind is Kind.DATETIME:
        item = {
            "type": "string",
            "pattern": _DATETIME_PATTERN,
            "description": f"Obsidian form {OBSIDIAN_DATETIME.replace('%', '')}",
        }
    elif kind is Kind.ENUM:
        item = {"enum": list(spec.values)}
    elif kind is Kind.RELATION:
        item = {"type": "string", "pattern": _WIKILINK_PATTERN}
    elif kind is Kind.URL:
        item = {"type": "string", "format": "uri"}
    else:
        item = {"type": "object"}
    return item


def _schema_for(spec: FieldSpec) -> dict[str, Any]:
    item = _item_schema(spec)
    if spec.list:
        schema: dict[str, Any] = {"type": "array", "items": item}
        if spec.min_items is not None:
            schema["minItems"] = spec.min_items
        if spec.max_items is not None:
            schema["maxItems"] = spec.max_items
    else:
        schema = item
    if spec.description:
        schema = {**schema, "description": spec.description}
    if spec.default is not None:
        schema = {**schema, "default": spec.default}
    return schema


def json_schema(typedef: TypeDef) -> dict[str, Any]:
    """The JSON form: a JSON Schema for the input object."""
    properties: dict[str, Any] = {"type": {"const": typedef.name}}
    for spec in _template_fields(typedef):
        properties[spec.name] = _schema_for(spec)
    properties["body"] = {"type": "string", "description": "Text before the first section"}
    properties["sections"] = {
        "type": "object",
        "description": "Section name to text",
        "properties": {name: {"type": "string"} for name in typedef.sections},
        "additionalProperties": {"type": "string"},
    }
    required = ["type"] + [s.name for s in typedef.fields.values() if s.required]
    if title_required(typedef):
        required.insert(1, "title")
    schema: dict[str, Any] = {
        "$schema": JSON_SCHEMA_DRAFT,
        "title": f"{typedef.name} (version {typedef.version})",
        "description": typedef.description,
        "type": "object",
        "properties": properties,
        "required": required,
        "not": {"anyOf": [{"required": [name]} for name in ENGINE_FIELDS]},
    }
    if typedef.extra_fields.value == "forbid":
        schema["additionalProperties"] = False
        properties.update(
            {
                name: _schema_for(spec)
                for name, spec in typedef.all_fields().items()
                if name not in ENGINE_FIELDS and name != "type"
            }
        )
    if typedef.strict_sections:
        del properties["body"]
        properties["body"] = {"const": ""}
        properties["sections"]["additionalProperties"] = False
    return schema
