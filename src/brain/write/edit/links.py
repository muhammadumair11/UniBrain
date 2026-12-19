"""Linking notes and renaming a note, with every link to it rewritten."""

from __future__ import annotations

import datetime as dt
import posixpath
from collections.abc import Callable
from pathlib import Path
from typing import Any

from brain.history.changelog import ConflictError, FileChange
from brain.kernel.io import fileio
from brain.kernel.io.lock import LockBusyError
from brain.kernel.notes.catalog import Catalog, ResolutionStatus
from brain.kernel.notes.links import Link, LinkKind, rewrite_links
from brain.kernel.notes.note import Note
from brain.kernel.notes.placement import safe_name
from brain.kernel.notes.version import upgrade_note
from brain.kernel.types import CAPTURE_EXCERPT, Kind, Registry
from brain.kernel.validation import Issue
from brain.secrets.notes import is_encrypted
from brain.write.edit.base import (
    EditResult,
    _error,
    _fail,
    _load,
    _Loaded,
    _now,
    _touch,
    locate,
)
from brain.write.edit.fields import update_field
from brain.write.gateway import PolicyRefusal
from brain.write.unit import UnitOfWork


def _link_text(catalog: Catalog, path: str) -> str:
    """How to link to `path`: by its name, or by its path when the name is shared."""
    stem = posixpath.basename(path)[:-3]
    if catalog.resolve(stem).status is ResolutionStatus.RESOLVED:
        return stem
    return path[:-3]


def link(
    unit: UnitOfWork,
    registry: Registry,
    ref: str,
    name: str,
    target_ref: str,
    *,
    by: str,
    now: dt.datetime | None = None,
) -> EditResult:
    """Add a typed relation from one note to another."""
    loaded, problem = _load(unit.index, registry, ref)
    if loaded is None:
        return _fail(problem) if problem else _fail()
    name = loaded.typedef.relation_field(name)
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
    return update_field(unit, registry, loaded.path, name, value, by=by, now=now, op="link")


def _points_to(catalog: Catalog, text: str, from_path: str) -> str | None:
    inner = text.strip()
    if not (inner.startswith("[[") and inner.endswith("]]")):
        return None
    result = catalog.resolve(inner[2:-2].split("|")[0].split("#")[0], from_path)
    return result.path if result.status is ResolutionStatus.RESOLVED else None


# ---------------------------------------------------------------------------------- rename


def rename(
    unit: UnitOfWork,
    registry: Registry,
    ref: str,
    new_title: str,
    *,
    by: str,
    now: dt.datetime | None = None,
) -> EditResult:
    """Rename a note and rewrite every link to it, in every note, as one undoable change."""
    root = unit.root
    moment = _now(now)
    loaded, problem = _load(unit.index, registry, ref)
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
    taken = _target_problem(root, catalog, old_path, new_path)
    if taken is not None:
        return _fail(taken)

    try:
        files = _rename_files(root, loaded, new_stem, new_path, new_title, moment)
    except ValueError as exc:
        return _fail(
            _error(
                "migration-blocked",
                "type_version",
                str(exc),
                "Review linked records before renaming.",
            )
        )

    try:
        submission = unit.submit(
            loaded.typedef,
            registry=loaded.registry,
            op="rename",
            by=by,
            now=moment,
            note_id=loaded.note_id,
            files=files,
            summary=f"rename '{old_path}' to '{new_path}'",
            details={
                "from": old_path,
                "to": new_path,
                "links_updated": len(files) - 2,
                **({"migration": loaded.migration} if loaded.migration else {}),
            },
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


def _target_problem(root: Path, catalog: Catalog, old_path: str, new_path: str) -> Issue | None:
    """Why the note can't move to `new_path`, if it can't."""
    if new_path.casefold() == old_path.casefold():
        return _error(
            "case-only-rename",
            "title",
            "only the letter case would change",
            "rename to a different name, or change the case in Obsidian",
        )
    if catalog.get(new_path) is not None or fileio.vault_path(root, new_path).exists():
        return _error("name-taken", "title", f"{new_path} already exists", "choose another name")
    return None


def _rename_files(
    root: Path,
    loaded: _Loaded,
    new_stem: str,
    new_path: str,
    new_title: str,
    moment: dt.datetime,
) -> list[FileChange]:
    """The renamed note plus every note whose links to it change."""
    catalog = loaded.catalog
    old_path = loaded.path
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
            files += [
                FileChange(old_path, loaded.original, None),
                FileChange(new_path, None, rewritten),
            ]
        elif rewritten != text:
            linked = Note.parse(rewritten)
            name = linked.get("type")
            if isinstance(name, str) and name in loaded.registry:
                linked, changes = upgrade_note(linked, loaded.registry[name])
                loaded.migration.extend(f"linked {name}: {change}" for change in changes)
                rewritten = linked.render()
            files.append(FileChange(entry.path, text, rewritten))
    return files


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
