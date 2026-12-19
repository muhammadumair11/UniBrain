"""Edits to a note's body: replace a section or append a dated entry."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from brain.kernel.notes.body import (
    SectionError,
    append_entry,
    replace_section,
    restore_headings,
    section_text,
)
from brain.kernel.notes.links import body_links
from brain.kernel.notes.note import Note
from brain.kernel.notes.record import (
    follows_sections,
)
from brain.kernel.notes.titlelinks import TitleLinks
from brain.kernel.types import Registry
from brain.write.edit.base import (
    EditResult,
    _commit,
    _error,
    _fail,
    _load,
    _now,
    _touch,
)
from brain.write.unit import UnitOfWork


@dataclass(frozen=True)
class _BodyEdit:
    """What a body edit does: the change to the body text, its operation name and details."""

    edit: Callable[[str], str]
    op: str
    details: dict[str, Any]
    create: bool = False


def _edit_body(
    unit: UnitOfWork,
    registry: Registry,
    ref: str,
    change: _BodyEdit,
    *,
    by: str,
    now: dt.datetime | None,
) -> EditResult:
    edit, op, details = change.edit, change.op, change.details
    moment = _now(now)
    loaded, problem = _load(unit.index, registry, ref)
    if loaded is None:
        return _fail(problem) if problem else _fail()
    note = Note.parse(loaded.text)
    try:
        body = note.body
        if change.create and loaded.typedef.strict_sections:
            body = restore_headings(body, loaded.typedef.sections)
        new_body = edit(body)
    except SectionError as exc:
        fix = (
            "Read and preserve existing text."
            if unit.context.information_only
            else "use an existing heading, or create it"
        )
        return _fail(_error("section", details.get("heading"), str(exc), fix))
    # Links the edit adds by title become links Obsidian resolves; existing links stay.
    existing = frozenset(link.target for link in body_links(note.body))
    new_body = TitleLinks(loaded.catalog, loaded.path).text(new_body, skip=existing)
    if new_body == note.body:
        return EditResult(ok=True, path=loaded.path)
    if loaded.typedef.strict_sections and not follows_sections(new_body, loaded.typedef):
        return _fail(
            _error(
                "section-layout",
                "sections",
                "The edit would change the note layout.",
                f"Use the headings from 'unibrain template {loaded.typedef.name}'.",
            )
        )
    note.body = new_body
    _touch(note, moment)
    return _commit(unit, loaded, note.render(), op=op, by=by, now=moment, details=details)


def update_section(  # noqa: PLR0913
    unit: UnitOfWork,
    registry: Registry,
    ref: str,
    heading: str,
    text: str,
    *,
    by: str,
    create: bool = False,
    now: dt.datetime | None = None,
) -> EditResult:
    """Replace the text under one heading (or add the section with `create`)."""

    def replace(body: str) -> str:
        if unit.context.information_only:
            current = section_text(body, heading)
            if current and current.strip():
                if current.strip() == text.strip():
                    return body
                raise SectionError("Migration cannot replace a populated section.")
        return replace_section(body, heading, text, create=create)

    return _edit_body(
        unit,
        registry,
        ref,
        _BodyEdit(
            replace,
            op="update_section",
            details={"heading": heading},
            create=create,
        ),
        by=by,
        now=now,
    )


def append(  # noqa: PLR0913
    unit: UnitOfWork,
    registry: Registry,
    ref: str,
    heading: str,
    text: str,
    *,
    by: str,
    date: dt.date | None = None,
    now: dt.datetime | None = None,
) -> EditResult:
    """Add a dated entry under a heading, e.g. a status update. Creates the heading if needed."""
    moment = _now(now)
    entry = (date or moment.date()).isoformat()

    def add(body: str) -> str:
        if unit.context.information_only:
            current = section_text(body, heading)
            if not current or not current.strip():
                raise SectionError("Use update_section for an empty template section.")
            prior = current.replace("\r\n", "\n").strip()
            addition = text.replace("\r\n", "\n").strip()
            if f"\n\n{addition}\n\n" in f"\n\n{prior}\n\n":
                return body
        return append_entry(body, heading, entry, text)

    return _edit_body(
        unit,
        registry,
        ref,
        _BodyEdit(
            add,
            op="append",
            details={"heading": heading, "entry": entry},
        ),
        by=by,
        now=moment,
    )


# ---------------------------------------------------------------------------------- links
