"""Creating a note from a filled template or JSON.

This is the first half of the engine's single door. The steps are always the same:

1. **Read** the input (Markdown template or JSON) into a record (`brain.kernel.notes.record`).
2. **Refuse engine fields**: `id`, `created`, `updated`, `type_version` and `source` are set
   by the engine, so no caller can forge them (an AI can't claim `source: owner`).
3. **Normalise** values against the type, then **validate** at the input stage.
4. **Check** the rest: a title where the file name needs one, a reachable starting status,
   at most one note for singleton types.
5. **Complete** the note: a new ID, `created`, `type_version`, `source`, the initial `status`.
6. **Validate again** as a stored note, **place** it (`brain.kernel.notes.placement`),
   and **render** it.
7. **Write** it atomically, refusing to overwrite anything, and **log** it.

Links to notes that don't exist yet, or that could mean several notes, are warnings, not
errors: the owner may be about to create them.

Whether the note is written at once or waits in the review queue is decided by the unit of
work (`brain.write.unit`) the caller passes in, which judges the change by the policy rules.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from brain.history.changelog import Change, ConflictError, FileChange
from brain.kernel.io.lock import LockBusyError
from brain.kernel.notes.catalog import Catalog, ResolutionStatus
from brain.kernel.notes.health import health_entry
from brain.kernel.notes.ids import new_id
from brain.kernel.notes.links import body_links, property_links
from brain.kernel.notes.note import Note
from brain.kernel.notes.placement import PlacementError, place
from brain.kernel.notes.record import (
    Record,
    follows_sections,
    render,
)
from brain.kernel.notes.titlelinks import TitleLinks
from brain.kernel.policy import is_ai
from brain.kernel.types import CAPTURE_EXCERPT, UNIVERSAL_FIELDS, Registry, TypeDef
from brain.kernel.validation import Issue, Severity, Stage, errors, validate
from brain.secrets.notes import encrypt_note
from brain.write.create_checks import _error, checked_record, singleton_problem
from brain.write.gateway import PolicyRefusal
from brain.write.queue import Proposal
from brain.write.unit import UnitOfWork

_SOURCE_FIELD = UNIVERSAL_FIELDS["source"]


@dataclass
class CreateResult:
    ok: bool
    path: str | None = None
    id: str | None = None
    text: str | None = None
    issues: list[Issue] = field(default_factory=list)
    written: bool = False
    change: Change | None = None
    proposal: Proposal | None = None  # set when the change waits for review


def _failed(issues: list[Issue]) -> CreateResult:
    return CreateResult(ok=False, issues=issues)


def _protect_health(complete: Record, source: str) -> None:
    if (
        is_ai(source)
        and complete.fields.get("sensitivity") not in ("confidential", "secret")
        and health_entry(complete.fields, "\n".join([complete.intro, *complete.sections.values()]))
    ):
        complete.fields["sensitivity"] = "confidential"


def create_note(  # noqa: PLR0913
    unit: UnitOfWork,
    registry: Registry,
    content: Mapping[str, Any] | str,
    *,
    source: str,
    now: dt.datetime | None = None,
    make_id: Callable[[dt.datetime], str] | None = None,
    dry_run: bool = False,
    note_key: bytes | None = None,
    force_review: bool = False,
    catalog: Catalog | None = None,
    capture_excerpt: str | None = None,
) -> CreateResult:
    """Create one note. Returns the result; never raises for bad input.

    `catalog` reuses a catalog the caller already has, instead of scanning the vault again
    .
    """
    vault_root = unit.root
    now = (now or dt.datetime.now()).replace(microsecond=0)
    if not _source_ok(source):
        raise ValueError(f"source {source!r} must be owner, ai:<client> or import:<name>")

    checked = checked_record(content, registry, source=source, note_key=note_key)
    if isinstance(checked, list):
        return _failed(checked)
    record, typedef, encrypted = checked

    catalog = catalog if catalog is not None else unit.index.catalog(registry)
    singleton = singleton_problem(catalog, typedef)
    if singleton is not None:
        return _failed([singleton])

    completed = _complete(
        record,
        typedef,
        catalog,
        now=now,
        make_id=make_id,
        source=source,
        capture_excerpt=capture_excerpt,
    )
    if isinstance(completed, Issue):
        return _failed([completed])
    complete, note_id = completed
    _protect_health(complete, source)

    stored_issues = validate(complete.fields, registry, stage=Stage.STORED)
    if errors(stored_issues):
        return _failed(stored_issues)

    placed = _placed_text(vault_root, catalog, typedef, complete, now)
    if isinstance(placed, Issue):
        return _failed([placed])
    path, text = placed
    warnings = [i for i in stored_issues if i.severity is Severity.WARNING]
    if encrypted:
        assert note_key is not None
        text = encrypt_note(text, note_key)
    else:
        warnings += _link_warnings(catalog, complete, path)

    if dry_run:
        return CreateResult(ok=True, path=path, id=note_id, text=text, issues=warnings)
    try:
        submission = unit.submit(
            typedef,
            registry=registry,
            op="create",
            by=source,
            now=now,
            note_id=note_id,
            files=[FileChange(path, None, text)],
            details={
                "type": typedef.name,
                **(
                    {"proposes_contradiction": True}
                    if (typedef.name == "claim" and complete.fields.get("contradicts"))
                    else {}
                ),
            },
            summary=f"create {typedef.name} '{path}'",
            force_review=force_review,
        )
    except PolicyRefusal as exc:
        return _failed(
            [
                _error(
                    "restricted",
                    "type",
                    str(exc),
                    "Check the policy or propose the change for chat confirmation",
                )
            ]
        )
    except (ConflictError, FileExistsError) as exc:
        return _failed(
            [_error("conflict", None, str(exc), "try again; another write took the name")]
        )
    except LockBusyError as exc:
        return _failed([_error("busy", None, str(exc), "wait a moment, then retry")])
    return CreateResult(
        ok=True,
        path=path,
        id=note_id,
        text=text,
        issues=warnings,
        written=submission.change is not None,
        change=submission.change,
        proposal=submission.proposal,
    )


def _complete(
    record: Record,
    typedef: TypeDef,
    catalog: Catalog,
    *,
    now: dt.datetime,
    make_id: Callable[[dt.datetime], str] | None,
    source: str,
    capture_excerpt: str | None,
) -> tuple[Record, str] | Issue:
    """Resolve title links and add the engine fields; the complete record and its new ID."""
    # Links written by title become links Obsidian resolves.
    links = TitleLinks(catalog)
    fields = {key: links.value(value) for key, value in record.fields.items()}
    record = Record(
        fields,
        links.text(record.intro),
        {name: links.text(text) for name, text in record.sections.items()},
    )
    if typedef.name == "person":
        fields.setdefault("review_after", now.date() + dt.timedelta(days=180))
    note_id = (make_id or (lambda moment: new_id(timestamp_ms=int(moment.timestamp() * 1000))))(now)
    fields["id"] = note_id
    fields["created"] = now.strftime("%Y-%m-%dT%H:%M")
    fields["type_version"] = typedef.version
    fields["source"] = source
    if typedef.stateful and fields.get("status") is None:
        fields["status"] = typedef.initial
    if "sensitivity" not in fields and typedef.sensitivity_default.value != "personal":
        fields["sensitivity"] = typedef.sensitivity_default.value
    if capture_excerpt is not None:
        if fields.get("sensitivity") == "secret":
            return _error(
                "capture-secret",
                CAPTURE_EXCERPT,
                "Secret records cannot store a capture excerpt.",
                "Leave the excerpt out of this record.",
            )
        fields[CAPTURE_EXCERPT] = capture_excerpt
    return Record(fields, record.intro, record.sections), note_id


def _placed_text(
    vault_root: Path, catalog: Catalog, typedef: TypeDef, complete: Record, now: dt.datetime
) -> tuple[str, str] | Issue:
    """The note's path and rendered text, checked against the type's section layout."""
    try:
        path = place(
            typedef, complete.fields, now, lambda candidate: _taken(vault_root, catalog, candidate)
        )
    except PlacementError as exc:
        return _error("placement", "title", str(exc), "give the note a usable title")

    text = render(complete, typedef)
    if typedef.strict_sections and not follows_sections(Note.parse(text).body, typedef):
        return _error(
            "section-layout",
            "sections",
            "This record needs its declared sections without an introduction.",
            f"Use the headings from 'unibrain template {typedef.name}'.",
        )
    return path, text


def _source_ok(source: str) -> bool:
    import re

    return bool(_SOURCE_FIELD.pattern and re.search(_SOURCE_FIELD.pattern, source))


def _taken(root: Path, catalog: Catalog, candidate: str) -> bool:
    return catalog.get(candidate) is not None or (root / PurePosixPath(candidate)).exists()


def _link_warnings(catalog: Catalog, record: Record, path: str) -> list[Issue]:
    titles = TitleLinks(catalog)
    links = property_links(record.fields)
    body = "\n".join([record.intro, *record.sections.values()])
    links += body_links(body)
    warnings = []
    for link in links:
        if link.is_self_link:
            continue
        result = catalog.resolve(link, path)
        shared = titles.shared(link.target)
        if result.status is ResolutionStatus.MISSING and shared:
            warnings.append(
                Issue(
                    Severity.WARNING,
                    "ambiguous-title",
                    link.field,
                    f"[[{link.target}]] is the title of several notes: {', '.join(shared)}",
                    "link with the file name, e.g. [[2026-11-30 Title|Title]]",
                )
            )
        elif result.status is ResolutionStatus.MISSING:
            warnings.append(
                Issue(
                    Severity.WARNING,
                    "missing-link",
                    link.field,
                    f"[[{link.target}]] doesn't exist yet",
                    "create that note, or check the spelling",
                )
            )
        elif result.status is ResolutionStatus.AMBIGUOUS:
            options = ", ".join(result.candidates)
            warnings.append(
                Issue(
                    Severity.WARNING,
                    "ambiguous-link",
                    link.field,
                    f"[[{link.target}]] could mean several notes: {options}",
                    "link with the folder path, e.g. [[Folder/Name]]",
                )
            )
    return warnings
