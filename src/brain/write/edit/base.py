"""Shared edit machinery: find and load a note, check new problems, and commit one edit."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from brain.history.changelog import Change, ConflictError, FileChange
from brain.index.store import Index
from brain.kernel.io import fileio
from brain.kernel.io.lock import LockBusyError
from brain.kernel.notes.catalog import Catalog, ResolutionStatus
from brain.kernel.notes.health import health_entry
from brain.kernel.notes.ids import is_valid_id
from brain.kernel.notes.note import Note
from brain.kernel.notes.record import (
    ENGINE_FIELDS,
    OBSIDIAN_DATETIME,
)
from brain.kernel.notes.version import upgrade_note
from brain.kernel.policy import is_ai
from brain.kernel.types import Registry, TypeDef
from brain.kernel.validation import Issue, Severity, errors, validate
from brain.secrets.notes import is_encrypted
from brain.write.gateway import PolicyRefusal
from brain.write.queue import Proposal, list_proposals
from brain.write.unit import UnitOfWork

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
    original: str
    migration: list[str]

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


def _load(index: Index, registry: Registry, ref: str) -> tuple[_Loaded | None, Issue | None]:
    root = index.root
    catalog = index.catalog(registry)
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
    typedef = registry[type_name]
    try:
        note, changes = upgrade_note(note, typedef)
    except ValueError as exc:
        return None, _error(
            "migration-blocked",
            "type_version",
            str(exc),
            "Check the note and type definition before retrying.",
        )
    return _Loaded(path, note.render(), note, typedef, catalog, registry, text, changes), None


def _new_errors(before: dict[str, Any], after: dict[str, Any], registry: Registry) -> list[Issue]:
    old = {(i.code, i.field, i.message) for i in errors(validate(before, registry))}
    return [i for i in errors(validate(after, registry)) if (i.code, i.field, i.message) not in old]


def _touch(note: Note, now: dt.datetime) -> None:
    note.set("updated", now.strftime(OBSIDIAN_DATETIME))


def _commit(
    unit: UnitOfWork,
    loaded: _Loaded,
    new_text: str,
    *,
    op: str,
    by: str,
    now: dt.datetime,
    details: dict[str, Any],
) -> EditResult:
    if unit.context.information_only and any(
        item.path == loaded.path and item.before == loaded.original
        for proposal in list_proposals(unit.root)
        if proposal.details.get("migration") == "information-only"
        for item in proposal.files
    ):
        return _fail(
            _error(
                "migration-pending",
                None,
                "An edit to this record is awaiting review.",
                "Resolve the existing proposal first. Then read the record again.",
            )
        )
    if is_ai(by) and new_text != loaded.original:
        updated = Note.parse(new_text)
        if updated.get("sensitivity") not in ("confidential", "secret") and health_entry(
            updated.fields(), updated.body
        ):
            updated.set("sensitivity", "confidential")
            new_text = updated.render()
    if unit.context.information_only and Note.parse(new_text).get("sensitivity") in (
        "secret",
        "confidential",
    ):
        return _fail(
            _error(
                "information-only",
                None,
                "Protected content requires separate handling.",
                "Defer this change without reducing its protection.",
            )
        )
    summary = f"{op.replace('_', ' ')} on '{loaded.path}'"
    if loaded.migration:
        details = {**details, "migration": loaded.migration}
        summary += " (" + ", ".join(loaded.migration) + ")"
    try:
        submission = unit.submit(
            loaded.typedef,
            registry=loaded.registry,
            op=op,
            by=by,
            now=now,
            note_id=loaded.note_id,
            details=details,
            summary=summary,
            files=[FileChange(loaded.path, loaded.original, new_text)],
            force_review=unit.context.information_only
            and (op in ("append", "transition") or details.get("field") == "use_limits"),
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
