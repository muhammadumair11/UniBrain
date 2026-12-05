"""Creating a note from a filled template or JSON.

This is the first half of the engine's single door. The steps are always the same:

1. **Read** the input (Markdown template or JSON) into a record (`brain.core.record`).
2. **Refuse engine fields**: `id`, `created`, `updated`, `type_version` and `source` are set
   by the engine, so no caller can forge them (an AI can't claim `source: owner`).
3. **Normalise** values against the type, then **validate** at the input stage.
4. **Check** the rest: a title where the file name needs one, a reachable starting status,
   at most one note for singleton types.
5. **Complete** the note: a new ID, `created`, `type_version`, `source`, the initial `status`.
6. **Validate again** as a stored note, **place** it (`brain.core.placement`), and **render** it.
7. **Write** it atomically, refusing to overwrite anything, and **log** it.

Links to notes that don't exist yet, or that could mean several notes, are warnings, not
errors: the owner may be about to create them.

Whether the note is written at once or waits in the review queue is decided by the policy
gateway (`brain.write.gateway`).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from brain.core.catalog import Catalog, ResolutionStatus
from brain.core.ids import new_id
from brain.core.links import body_links, property_links
from brain.core.lock import LockBusyError
from brain.core.note import Note
from brain.core.placement import PlacementError, place
from brain.core.record import (
    ENGINE_FIELDS,
    Record,
    RecordError,
    follows_sections,
    from_input,
    normalise,
    render,
)
from brain.core.templates import title_required
from brain.core.titlelinks import TitleLinks
from brain.core.types import CAPTURE_EXCERPT, UNIVERSAL_FIELDS, Registry
from brain.core.validate import Issue, Severity, Stage, check_transition, errors, validate
from brain.history.changelog import Change, ConflictError, FileChange
from brain.index.store import fast_catalog
from brain.secrets.notes import encrypt_note
from brain.write.gateway import PolicyRefusal, submit
from brain.write.queue import Proposal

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


def _error(code: str, field_name: str | None, message: str, fix: str) -> Issue:
    return Issue(Severity.ERROR, code, field_name, message, fix)


def _failed(issues: list[Issue]) -> CreateResult:
    return CreateResult(ok=False, issues=issues)


def create_note(
    vault_root: Path,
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
    now = (now or dt.datetime.now()).replace(microsecond=0)
    if not _source_ok(source):
        raise ValueError(f"source {source!r} must be owner, ai:<client> or import:<name>")

    try:
        record = from_input(content)
    except RecordError as exc:
        return _failed(
            [
                _error(
                    "unreadable-input",
                    None,
                    str(exc),
                    "send a filled template from 'unibrain template <type>', or JSON",
                )
            ]
        )

    forged = [name for name in ENGINE_FIELDS if name in record.fields]
    if forged:
        return _failed(
            [
                _error(
                    "engine-field",
                    name,
                    f"'{name}' is set by the engine",
                    f"remove '{name}' from the input",
                )
                for name in forged
            ]
        )

    issues = validate(record.fields, registry, stage=Stage.INPUT)
    if errors(issues):
        return _failed(issues)
    typedef = registry[str(record.type_name)]
    encrypted = record.fields.get("encrypted") is True
    if encrypted and (
        source != "owner"
        or note_key is None
        or typedef.name == "secret"
        or record.fields.get("sensitivity", "confidential") != "confidential"
    ):
        return _failed(
            [
                _error(
                    "encrypted-note",
                    "encrypted",
                    "Encrypted notes require an unlocked owner and confidential sensitivity.",
                    "Use unlock for a new confidential note, or secret add for a secret.",
                )
            ]
        )
    if encrypted:
        record.fields["sensitivity"] = "confidential"
    record = normalise(record, typedef)
    for name, spec in typedef.fields.items():  # type defaults, the same for every input form
        if spec.default is not None and name not in record.fields:
            record.fields[name] = spec.default
    issues = validate(record.fields, registry, stage=Stage.INPUT)
    if errors(issues):
        return _failed(issues)

    if title_required(typedef) and not isinstance(record.fields.get("title"), str):
        return _failed(
            [
                _error(
                    "missing-field",
                    "title",
                    "this type names notes after their title",
                    "add a short title, e.g. title: Pin library versions",
                )
            ]
        )

    status = record.fields.get("status")
    if typedef.stateful and status is not None and status != typedef.initial:
        problems = check_transition(typedef, typedef.initial, str(status), record.fields)
        if problems:
            return _failed(problems)

    catalog = catalog if catalog is not None else fast_catalog(vault_root, registry)
    if typedef.singleton:
        existing = [e.path for e in catalog.notes() if e.type == typedef.name]
        if existing:
            return _failed(
                [
                    _error(
                        "singleton-exists",
                        "type",
                        f"there is already a {typedef.name} note: {existing[0]}",
                        "update that note instead of creating another",
                    )
                ]
            )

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
            return _failed(
                [
                    _error(
                        "capture-secret",
                        CAPTURE_EXCERPT,
                        "Secret records cannot store a capture excerpt.",
                        "Leave the excerpt out of this record.",
                    )
                ]
            )
        fields[CAPTURE_EXCERPT] = capture_excerpt
    complete = Record(fields, record.intro, record.sections)

    stored_issues = validate(complete.fields, registry, stage=Stage.STORED)
    if errors(stored_issues):
        return _failed(stored_issues)

    try:
        path = place(
            typedef, complete.fields, now, lambda candidate: _taken(vault_root, catalog, candidate)
        )
    except PlacementError as exc:
        return _failed([_error("placement", "title", str(exc), "give the note a usable title")])

    text = render(complete, typedef)
    if typedef.strict_sections and not follows_sections(Note.parse(text).body, typedef):
        return _failed(
            [
                _error(
                    "section-layout",
                    "sections",
                    "This record needs its declared sections without an introduction.",
                    f"Use the headings from 'unibrain template {typedef.name}'.",
                )
            ]
        )
    warnings = [i for i in stored_issues if i.severity is Severity.WARNING]
    if encrypted:
        assert note_key is not None
        text = encrypt_note(text, note_key)
    else:
        warnings += _link_warnings(catalog, complete, path)

    if dry_run:
        return CreateResult(ok=True, path=path, id=note_id, text=text, issues=warnings)
    try:
        submission = submit(
            vault_root,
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
                    if (typedef.name == "claim" and fields.get("contradicts"))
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
