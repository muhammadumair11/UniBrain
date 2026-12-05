"""Changing existing notes: fields, sections, dated entries, links and renames.

Every operation follows the same rules:

* The note can be named by its **ID**, its **vault path** or its **title** (as a link would
  name it). An ambiguous title is refused with the candidates, never guessed.
* Only what the operation is about changes (surgical edits), plus the `updated`
  field, which the engine keeps current.
* The result is validated. A change is refused only for problems **it** introduces; problems the
  note already had (perhaps from the owner's own edits in Obsidian) don't block unrelated edits.
* Fields the engine owns (`id`, `type`, `created`, `updated`, `type_version`, `source`) can't be
  set through an edit.
* Every change is logged with full before and after text, so it can be undone exactly.
  Setting a field to the value it already has is not a change and is not logged.

The review queue is not in front of these yet; they are the engine's internal building
blocks until it is.
"""

from __future__ import annotations

import datetime as dt
import posixpath
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brain.core import fileio
from brain.core.body import SectionError, append_entry, replace_section
from brain.core.catalog import Catalog, ResolutionStatus
from brain.core.ids import is_valid_id
from brain.core.links import Link, LinkKind, body_links, rewrite_links
from brain.core.lock import LockBusyError
from brain.core.note import FrontmatterError, Note
from brain.core.placement import safe_name
from brain.core.record import ENGINE_FIELDS, OBSIDIAN_DATETIME, follows_sections, normalise_value
from brain.core.titlelinks import TitleLinks
from brain.core.types import CAPTURE_EXCERPT, ExtraFields, Kind, Registry, TypeDef
from brain.core.validate import Issue, Severity, check_transition, errors, validate
from brain.history.changelog import Change, ConflictError, FileChange
from brain.index.store import fast_catalog
from brain.secrets.notes import is_encrypted
from brain.write.gateway import PolicyRefusal, submit
from brain.write.queue import Proposal

ENGINE_OWNED = (*ENGINE_FIELDS, "type")


@dataclass
class EditResult:
    ok: bool
    path: str | None = None
    change: Change | None = None
    issues: list[Issue] = field(default_factory=list)
    proposal: Proposal | None = None  # set when the change waits for the owner's review

    @property
    def changed(self) -> bool:
        return self.change is not None

    @property
    def queued(self) -> bool:
        return self.proposal is not None


def _error(code: str, field_name: str | None, message: str, fix: str) -> Issue:
    return Issue(Severity.ERROR, code, field_name, message, fix)


def _fail(*issues: Issue) -> EditResult:
    return EditResult(ok=False, issues=list(issues))


@dataclass
class _Loaded:
    path: str
    text: str
    note: Note
    typedef: TypeDef
    catalog: Catalog
    registry: Registry

    @property
    def note_id(self) -> str | None:
        value = self.note.get("id")
        return value if is_valid_id(value) else None


def locate(catalog: Catalog, ref: str) -> tuple[str | None, Issue | None]:
    """Find a note by ID, vault path or title."""
    ref = ref.strip()
    if is_valid_id(ref):
        path = catalog.path_for_id(ref)
        if path is None:
            return None, _error(
                "not-found", None, f"no note has the ID {ref}", "check the ID with 'unibrain find'"
            )
        return path, None
    entry = catalog.get(ref) or catalog.get(ref + ".md")
    if entry is not None and entry.is_note:
        return entry.path, None
    target = ref[2:-2] if ref.startswith("[[") and ref.endswith("]]") else ref
    result = catalog.resolve(target.split("|")[0])
    if result.status is ResolutionStatus.RESOLVED and result.path and result.path.endswith(".md"):
        return result.path, None
    if result.status is ResolutionStatus.AMBIGUOUS:
        options = ", ".join(result.candidates)
        return None, _error(
            "ambiguous",
            None,
            f"'{ref}' could mean several notes: {options}",
            "name it by its path or ID instead",
        )
    titles = catalog.find_by_title(ref)
    if len(titles) == 1:
        return titles[0], None
    if titles:
        return None, _error(
            "ambiguous",
            None,
            f"'{ref}' could mean several notes: {', '.join(titles)}",
            "name it by its path or ID instead",
        )
    return None, _error(
        "not-found",
        None,
        f"there is no note '{ref}'",
        "check the name with 'unibrain find', or create the note first",
    )


def _load(root: Path, registry: Registry, ref: str) -> tuple[_Loaded | None, Issue | None]:
    catalog = fast_catalog(root, registry)
    path, problem = locate(catalog, ref)
    if path is None:
        return None, problem
    text = fileio.read_text(root, path)
    if text is None:
        return None, _error("not-found", None, f"{path} disappeared", "try again")
    note = Note.parse(text)
    if is_encrypted(note):
        return None, _error(
            "encrypted-note",
            "encrypted",
            "This record has an encrypted body.",
            "Use an unlocked read to view the record. Create a new encrypted note for revisions.",
        )
    if note.frontmatter_error is not None:
        return None, _error(
            "unreadable-frontmatter",
            None,
            str(note.frontmatter_error),
            "fix the note's properties in Obsidian first",
        )
    type_name = note.get("type")
    if not isinstance(type_name, str) or type_name not in registry:
        return None, _error(
            "unknown-type",
            "type",
            f"{path} has no known type ({type_name!r})",
            "give the note a 'type' from 'unibrain types' first",
        )
    return _Loaded(path, text, note, registry[type_name], catalog, registry), None


def _new_errors(before: dict[str, Any], after: dict[str, Any], registry: Registry) -> list[Issue]:
    old = {(i.code, i.field, i.message) for i in errors(validate(before, registry))}
    return [i for i in errors(validate(after, registry)) if (i.code, i.field, i.message) not in old]


def _touch(note: Note, now: dt.datetime) -> None:
    note.set("updated", now.strftime(OBSIDIAN_DATETIME))


def _commit(
    root: Path,
    loaded: _Loaded,
    new_text: str,
    *,
    op: str,
    by: str,
    now: dt.datetime,
    details: dict[str, Any],
) -> EditResult:
    summary = f"{op.replace('_', ' ')} on '{loaded.path}'"
    try:
        submission = submit(
            root,
            loaded.typedef,
            registry=loaded.registry,
            op=op,
            by=by,
            now=now,
            note_id=loaded.note_id,
            details=details,
            summary=summary,
            files=[FileChange(loaded.path, loaded.text, new_text)],
        )
    except PolicyRefusal as exc:
        return _fail(
            _error("restricted", None, str(exc), "Check the policy or propose a chat decision")
        )
    except ConflictError as exc:
        return _fail(_error("conflict", None, str(exc), "read the note again, then retry"))
    except LockBusyError as exc:
        return _fail(_error("busy", None, str(exc), "wait a moment, then retry"))
    return EditResult(
        ok=True, path=loaded.path, change=submission.change, proposal=submission.proposal
    )


def _now(now: dt.datetime | None) -> dt.datetime:
    return (now or dt.datetime.now()).replace(microsecond=0)


# ---------------------------------------------------------------------------------- fields


def update_field(
    root: Path,
    registry: Registry,
    ref: str,
    name: str,
    value: Any,
    *,
    by: str,
    now: dt.datetime | None = None,
    op: str = "update_field",
) -> EditResult:
    """Set one field (`value=None` clears it). Status changes must follow the type's transitions."""
    moment = _now(now)
    if name in ENGINE_OWNED or name == "encrypted":
        return _fail(
            _error(
                "engine-field",
                name,
                f"'{name}' is managed by the engine",
                "it can't be changed with an edit",
            )
        )
    loaded, problem = _load(root, registry, ref)
    if loaded is None:
        return _fail(problem) if problem else _fail()
    value = TitleLinks(loaded.catalog, loaded.path).value(value)
    typedef = loaded.typedef
    if typedef.strict_sections and name == "title" and "{title}" in typedef.filename:
        return _fail(
            _error(
                "use-rename",
                "title",
                "The title and filename are kept together.",
                "Use unibrain rename to change the title.",
            )
        )
    if typedef.name == "prediction" and (
        name in {"outcome", "resolved_on"}
        or (name == "status" and value == "resolved")
        or (
            name in {"status", "probability", "statement"}
            and loaded.note.get("status") == "resolved"
        )
    ):
        return _fail(
            _error(
                "prediction-resolution",
                name,
                "Prediction resolution is recorded as one change.",
                "Use resolve for an open prediction. Use owner undo to correct a resolution.",
            )
        )
    spec = typedef.all_fields().get(name)
    if spec is None and typedef.extra_fields is ExtraFields.FORBID:
        return _fail(
            _error(
                "unknown-field",
                name,
                f"'{name}' is not a field of '{typedef.name}'",
                f"use one of: {', '.join(typedef.fields)}",
            )
        )
    if spec is not None and value is not None:
        if spec.list and isinstance(value, list):
            value = [normalise_value(spec.kind, item) for item in value]
        else:
            value = normalise_value(spec.kind, value)

    before = loaded.note.fields()
    note = Note.parse(loaded.text)
    try:
        changed = note.delete(name) if value is None else note.set(name, value)
    except FrontmatterError as exc:
        return _fail(
            _error("invalid-value", name, str(exc), "send a plain value (text, number, date, list)")
        )
    if not changed:
        return EditResult(ok=True, path=loaded.path)

    after = note.fields()
    if name == "status" and typedef.stateful:
        problems = check_transition(typedef, before.get("status"), str(value), after)
        if problems:
            return _fail(*problems)
    introduced = _new_errors(before, after, registry)
    if introduced:
        return _fail(*introduced)
    _touch(note, moment)
    details = {"field": name, "before": _jsonable(before.get(name)), "after": _jsonable(value)}
    if name == "status":
        op = "transition"
    return _commit(root, loaded, note.render(), op=op, by=by, now=moment, details=details)


def _jsonable(value: Any) -> Any:
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    return value


def resolve_prediction(
    root: Path,
    registry: Registry,
    ref: str,
    outcome: str,
    *,
    by: str,
    resolved_on: dt.date | None = None,
    now: dt.datetime | None = None,
) -> EditResult:
    loaded, problem = _load(root, registry, ref)
    if loaded is None:
        return _fail(problem) if problem else _fail()
    if loaded.typedef.name != "prediction":
        return _fail(
            _error(
                "not-prediction",
                "type",
                "This record is not a prediction.",
                "Select a prediction with find --types prediction.",
            )
        )
    before = loaded.note.fields()
    if before.get("status") == "resolved":
        return _fail(
            _error(
                "already-resolved",
                "status",
                "This prediction is already resolved.",
                "Use owner undo if the previous resolution needs correcting.",
            )
        )
    moment = _now(now)
    day = resolved_on or moment.date()
    note = loaded.note
    note.set("outcome", outcome)
    note.set("resolved_on", day)
    note.set("status", "resolved")
    after = note.fields()
    problems = check_transition(loaded.typedef, before.get("status"), "resolved", after)
    problems += _new_errors(before, after, registry)
    if problems:
        return _fail(*problems)
    _touch(note, moment)
    return _commit(
        root,
        loaded,
        note.render(),
        op="resolve",
        by=by,
        now=moment,
        details={"outcome": outcome, "resolved_on": day.isoformat()},
    )


# ---------------------------------------------------------------------------------- body


def revisit(
    root: Path, registry: Registry, ref: str, fields: dict[str, str], *, by: str
) -> EditResult:
    """Save the revisit fields together in one audited edit."""
    loaded, problem = _load(root, registry, ref)
    if loaded is None:
        return _fail(problem) if problem else _fail()
    if not fields.keys() <= loaded.typedef.fields.keys():
        return _fail(
            _error(
                "not-learnable",
                "depth",
                "This record has no learning schedule.",
                "Choose a note with learning fields.",
            )
        )
    note = loaded.note
    before = note.fields()
    for key, value in fields.items():
        note.set(key, value)
    if before == note.fields():
        return EditResult(ok=True, path=loaded.path)
    problems = _new_errors(before, note.fields(), registry)
    if problems:
        return _fail(*problems)
    now = _now(None)
    _touch(note, now)
    return _commit(
        root,
        loaded,
        note.render(),
        op="update_field",
        by=by,
        now=now,
        details={"field": "depth", **fields},
    )


def _edit_body(
    root: Path,
    registry: Registry,
    ref: str,
    edit: Callable[[str], str],
    *,
    op: str,
    by: str,
    now: dt.datetime | None,
    details: dict[str, Any],
) -> EditResult:
    moment = _now(now)
    loaded, problem = _load(root, registry, ref)
    if loaded is None:
        return _fail(problem) if problem else _fail()
    note = Note.parse(loaded.text)
    try:
        new_body = edit(note.body)
    except SectionError as exc:
        return _fail(
            _error(
                "section", details.get("heading"), str(exc), "use an existing heading, or create it"
            )
        )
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
    return _commit(root, loaded, note.render(), op=op, by=by, now=moment, details=details)


def update_section(
    root: Path,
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
    return _edit_body(
        root,
        registry,
        ref,
        lambda body: replace_section(body, heading, text, create=create),
        op="update_section",
        by=by,
        now=now,
        details={"heading": heading},
    )


def append(
    root: Path,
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
    return _edit_body(
        root,
        registry,
        ref,
        lambda body: append_entry(body, heading, entry, text),
        op="append",
        by=by,
        now=moment,
        details={"heading": heading, "entry": entry},
    )


# ---------------------------------------------------------------------------------- links


def _link_text(catalog: Catalog, path: str) -> str:
    """How to link to `path`: by its name, or by its path when the name is shared."""
    stem = posixpath.basename(path)[:-3]
    if catalog.resolve(stem).status is ResolutionStatus.RESOLVED:
        return stem
    return path[:-3]


def link(
    root: Path,
    registry: Registry,
    ref: str,
    name: str,
    target_ref: str,
    *,
    by: str,
    now: dt.datetime | None = None,
) -> EditResult:
    """Add a typed relation from one note to another."""
    loaded, problem = _load(root, registry, ref)
    if loaded is None:
        return _fail(problem) if problem else _fail()
    spec = loaded.typedef.fields.get(name)
    if spec is None or spec.kind is not Kind.RELATION:
        relations = [n for n, s in loaded.typedef.fields.items() if s.kind is Kind.RELATION]
        return _fail(
            _error(
                "not-a-relation",
                name,
                f"'{name}' is not a relation of '{loaded.typedef.name}'",
                f"use one of: {', '.join(relations) or 'none'}",
            )
        )
    target_path, problem = locate(loaded.catalog, target_ref)
    if target_path is None:
        return _fail(problem) if problem else _fail()
    target = loaded.catalog.get(target_path)
    if "*" not in spec.targets and (target is None or target.type not in spec.targets):
        found = target.type if target else None
        return _fail(
            _error(
                "wrong-target",
                name,
                f"'{name}' links to {' or '.join(spec.targets)}, but {target_path} is a {found}",
                f"link a {' or '.join(spec.targets)} note instead",
            )
        )

    wanted = f"[[{_link_text(loaded.catalog, target_path)}]]"
    current = loaded.note.get(name)
    existing = current if isinstance(current, list) else ([current] if current else [])
    for item in existing:
        if isinstance(item, str) and _points_to(loaded.catalog, item, loaded.path) == target_path:
            return EditResult(ok=True, path=loaded.path)
    if spec.list:
        value: Any = [*existing, wanted]
    elif existing:
        return _fail(
            _error(
                "already-linked",
                name,
                f"'{name}' already links to {existing[0]}",
                f'use update_field to replace it, e.g. {name}: "{wanted}"',
            )
        )
    else:
        value = wanted
    return update_field(root, registry, loaded.path, name, value, by=by, now=now, op="link")


def _points_to(catalog: Catalog, text: str, from_path: str) -> str | None:
    inner = text.strip()
    if not (inner.startswith("[[") and inner.endswith("]]")):
        return None
    result = catalog.resolve(inner[2:-2].split("|")[0].split("#")[0], from_path)
    return result.path if result.status is ResolutionStatus.RESOLVED else None


# ---------------------------------------------------------------------------------- rename


def rename(
    root: Path,
    registry: Registry,
    ref: str,
    new_title: str,
    *,
    by: str,
    now: dt.datetime | None = None,
) -> EditResult:
    """Rename a note and rewrite every link to it, in every note, as one undoable change."""
    moment = _now(now)
    loaded, problem = _load(root, registry, ref)
    if loaded is None:
        return _fail(problem) if problem else _fail()
    catalog = loaded.catalog
    new_stem = safe_name(new_title)
    if not new_stem:
        return _fail(
            _error(
                "invalid-value",
                "title",
                "the new name is empty after removing characters that can't be in file names",
                "choose a name with letters or digits",
            )
        )
    old_path = loaded.path
    new_path = posixpath.join(posixpath.dirname(old_path), f"{new_stem}.md")
    if new_path == old_path:
        return EditResult(ok=True, path=old_path)
    if new_path.casefold() == old_path.casefold():
        return _fail(
            _error(
                "case-only-rename",
                "title",
                "only the letter case would change",
                "rename to a different name, or change the case in Obsidian",
            )
        )
    if catalog.get(new_path) is not None or fileio.vault_path(root, new_path).exists():
        return _fail(
            _error("name-taken", "title", f"{new_path} already exists", "choose another name")
        )

    new_link_text = new_stem if not catalog.resolve(new_stem).candidates else new_path[:-3]
    files: list[FileChange] = []
    for entry in catalog.notes():
        source_path = old_path if entry.path == old_path else entry.path
        text = loaded.text if entry.path == old_path else fileio.read_text(root, entry.path)
        if text is None:
            continue
        rewritten = _rewrite_note_links(
            text, catalog, source_path, old_path, new_path, new_link_text
        )
        if entry.path == old_path:
            note = Note.parse(rewritten)
            if note.has_frontmatter and note.frontmatter_error is None:
                if isinstance(note.get("title"), str):
                    note.set("title", new_title.strip())
                _touch(note, moment)
                rewritten = note.render()
            files += [FileChange(old_path, text, None), FileChange(new_path, None, rewritten)]
        elif rewritten != text:
            files.append(FileChange(entry.path, text, rewritten))

    try:
        submission = submit(
            root,
            loaded.typedef,
            registry=loaded.registry,
            op="rename",
            by=by,
            now=moment,
            note_id=loaded.note_id,
            files=files,
            summary=f"rename '{old_path}' to '{new_path}'",
            details={"from": old_path, "to": new_path, "links_updated": len(files) - 2},
        )
    except PolicyRefusal as exc:
        return _fail(
            _error("restricted", None, str(exc), "Check the policy or propose a chat decision")
        )
    except ConflictError as exc:
        return _fail(_error("conflict", None, str(exc), "try the rename again"))
    except LockBusyError as exc:
        return _fail(_error("busy", None, str(exc), "wait a moment, then retry the rename"))
    return EditResult(
        ok=True, path=new_path, change=submission.change, proposal=submission.proposal
    )


def _rewrite_note_links(
    text: str, catalog: Catalog, source_path: str, old_path: str, new_path: str, new_link_text: str
) -> str:
    def transform(link: Link) -> str | None:
        if link.is_self_link:
            return None
        result = catalog.resolve(link, source_path)
        if result.status is not ResolutionStatus.RESOLVED or result.path != old_path:
            return None
        if link.kind is LinkKind.MARKDOWN:
            return (
                posixpath.relpath(new_path, posixpath.dirname(source_path) or ".")
                if link.target.startswith(("./", "../"))
                else new_path
            )
        if "/" in link.target:
            return new_path[:-3]
        return new_link_text

    note = Note.parse(text)
    if is_encrypted(note):
        return text
    if note.has_frontmatter and note.frontmatter_error is None:
        for key, value in note.fields().items():
            if key == CAPTURE_EXCERPT:
                continue
            new_value = _rewrite_value(value, transform)
            if new_value != value:
                note.set(key, new_value)
    note.body = rewrite_links(note.body, transform)
    return note.render()


def _rewrite_value(value: Any, transform: Callable[[Link], str | None]) -> Any:
    if isinstance(value, str) and "[[" in value:
        return rewrite_links(value, transform, body=False)
    if isinstance(value, list):
        return [_rewrite_value(item, transform) for item in value]
    if isinstance(value, dict):
        return {key: _rewrite_value(item, transform) for key, item in value.items()}
    return value
