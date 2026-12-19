"""Records: the one shape that every input becomes before it is written.

An AI or a person can hand the engine either a **filled Markdown template** or **JSON**.
Both are turned into the same `Record`, normalised against the note's type, and rendered into
note text by one function. That is what makes the two inputs produce byte-identical files.

JSON input is flat, like frontmatter, with two reserved keys:

.. code-block:: json

    {"type": "task", "title": "Pin versions", "due": "2026-12-01",
     "body": "optional text before the first section",
     "sections": {"Details": "Pin ultralytics, torch, onnx, onnxruntime."}}

In Markdown, sections are the ``## Heading`` blocks of the body; anything before the first one
is the intro. Deeper headings (``###``) stay inside their section.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from brain.kernel.notes.body import headings
from brain.kernel.notes.note import FrontmatterError, Note
from brain.kernel.types import CAPTURE_EXCERPT, UNIVERSAL_FIELDS, Kind, TypeDef

RESERVED_INPUT_KEYS = ("body", "sections")

# Fields only the engine may set on a new note. An AI can't claim `source: owner`.
ENGINE_FIELDS = ("id", "created", "updated", "type_version", "source", CAPTURE_EXCERPT)

# Order of fields in a written note: identity first, then the type's own fields in declared
# order, then the remaining universal fields, then anything extra in the order it was given.
LEADING_FIELDS = (
    "id",
    "type",
    "title",
    "status",
    "created",
    "updated",
    "type_version",
    "source",
    "sensitivity",
    "summary_hint",
)
TRAILING_UNIVERSAL = (
    "valid_from",
    "valid_to",
    "use_limits",
    "meta",
    "tags",
    "aliases",
    "cssclasses",
)

OBSIDIAN_DATETIME = "%Y-%m-%dT%H:%M"


class RecordError(ValueError):
    """Input that can't be read at all (bad JSON, bad frontmatter, wrong shape)."""


@dataclass
class Record:
    fields: dict[str, Any]
    intro: str = ""
    sections: dict[str, str] = field(default_factory=dict)

    @property
    def type_name(self) -> Any:
        return self.fields.get("type")


# ---------------------------------------------------------------------------------- reading


def _drop_empty(fields: Mapping[str, Any]) -> dict[str, Any]:
    """A template's untouched lines (`key:` with nothing after) mean "not given"."""
    return {
        key: value
        for key, value in fields.items()
        if value is not None and not (isinstance(value, str | list | dict) and len(value) == 0)
    }


def split_sections(body: str) -> tuple[str, dict[str, str]]:
    """Split a body into the intro and its ``## `` sections, in order."""
    intro: list[str] = []
    sections: dict[str, list[str]] = {}
    current: list[str] = intro
    in_fence = False
    for line in body.replace("\r\n", "\n").split("\n"):
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            in_fence = not in_fence
        if not in_fence and line.startswith("## ") and line[3:].strip():
            name = line[3:].strip()
            if name in sections:
                raise RecordError(f"the section '## {name}' appears twice; merge them into one")
            sections[name] = current = []
            continue
        current.append(line)
    return _clean("\n".join(intro)), {
        name: _clean("\n".join(lines)) for name, lines in sections.items()
    }


def _clean(text: str) -> str:
    return text.strip("\n").rstrip()


def from_markdown(text: str) -> Record:
    note = Note.parse(text)
    if not note.has_frontmatter:
        raise RecordError(
            "the template has no frontmatter; it must start with '---' and the fields"
        )
    try:
        fields = note.fields()
    except FrontmatterError as exc:
        raise RecordError(f"the frontmatter can't be read: {exc}") from exc
    for key in RESERVED_INPUT_KEYS:
        if key in fields:
            raise RecordError(f"'{key}' is reserved; write the text in the note body instead")
    intro, sections = split_sections(note.body)
    return Record(_drop_empty(fields), intro, sections)


def from_json(data: Mapping[str, Any] | str) -> Record:
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError as exc:
            raise RecordError(f"not valid JSON: {exc}") from exc
    if not isinstance(data, Mapping):
        raise RecordError("JSON input must be an object of fields")
    fields = {key: value for key, value in data.items() if key not in RESERVED_INPUT_KEYS}
    body = data.get("body", "")
    sections = data.get("sections", {})
    if not isinstance(body, str):
        raise RecordError("'body' must be text")
    if not isinstance(sections, Mapping) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in sections.items()
    ):
        raise RecordError("'sections' must map section names to text")
    # A body with '## ' headings is split into sections, as Markdown input is.
    intro, from_body = split_sections(body)
    given = {k.strip(): _clean(v) for k, v in sections.items()}
    for name in from_body.keys() & given.keys():
        raise RecordError(f"the section '## {name}' is in both 'body' and 'sections'; keep one")
    return Record(_drop_empty(fields), intro, {**from_body, **given})


def from_input(value: Mapping[str, Any] | str) -> Record:
    """A filled Markdown template, a JSON string, or an already-parsed JSON object."""
    if isinstance(value, str) and value.lstrip().startswith(("{", "[")):
        return from_json(value)
    if isinstance(value, str):
        return from_markdown(value)
    return from_json(value)


# ---------------------------------------------------------------------------------- normalising


def normalise_value(kind: Kind, value: Any) -> Any:
    if kind is Kind.DATE and isinstance(value, str):
        try:
            return dt.date.fromisoformat(value)
        except ValueError:
            return value  # left for validation to report
    if kind is Kind.DATETIME:
        if isinstance(value, dt.datetime):
            return value.strftime(OBSIDIAN_DATETIME + (":%S" if value.second else ""))
        if isinstance(value, str):
            try:
                parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return value
            return parsed.strftime(OBSIDIAN_DATETIME + (":%S" if parsed.second else ""))
    if kind is Kind.RELATION and isinstance(value, str):
        return value.strip()
    return value


def normalise(record: Record, typedef: TypeDef) -> Record:
    """Bring values into one canonical form, so Markdown and JSON input write the same file.

    Dates become dates; date-times become Obsidian's `YYYY-MM-DDTHH:MM` text. Values that can't
    be normalised are left alone for validation to report with a fix.
    """
    declared = typedef.all_fields()
    fields: dict[str, Any] = {}
    for name, value in record.fields.items():
        spec = declared.get(name)
        if spec is None:
            fields[name] = value
        elif spec.list and isinstance(value, list):
            fields[name] = [normalise_value(spec.kind, item) for item in value]
        else:
            fields[name] = normalise_value(spec.kind, value)
    return Record(fields, record.intro, dict(record.sections))


# ---------------------------------------------------------------------------------- rendering


def field_order(fields: Mapping[str, Any], typedef: TypeDef) -> list[str]:
    order = [name for name in LEADING_FIELDS if name in fields]
    order += [name for name in typedef.fields if name in fields]
    order += [name for name in TRAILING_UNIVERSAL if name in fields]
    order += [name for name in fields if name not in order]
    return order


def render(record: Record, typedef: TypeDef) -> str:
    """The note text for a record: frontmatter in a fixed order, then the type's sections."""
    note = Note.parse("")
    for name in field_order(record.fields, typedef):
        note.set(name, record.fields[name])

    blocks: list[str] = []
    if record.intro:
        blocks.append(record.intro + "\n")
    names = list(typedef.sections) + [s for s in record.sections if s not in typedef.sections]
    for name in names:
        content = record.sections.get(name, "")
        blocks.append(f"## {name}\n" + (f"\n{content}\n" if content else ""))
    body = "\n" + "\n".join(blocks) if blocks else ""
    return note.render() + body


def universal_names() -> set[str]:
    return set(UNIVERSAL_FIELDS) | {"status"}


def follows_sections(body: str, typedef: TypeDef) -> bool:
    """Check the canonical section order without altering a stored note."""
    try:
        intro, sections = split_sections(body)
    except RecordError:
        return False
    outline = headings(body)
    return (
        not intro
        and tuple(sections) == typedef.sections
        and tuple(h.text for h in outline if h.level <= 2) == typedef.sections
        and all(h.level >= 2 for h in outline)
    )
