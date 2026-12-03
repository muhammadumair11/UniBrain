"""Read a recorded note version at the end of a calendar day."""

import datetime as dt
from pathlib import Path
from typing import Any

from brain.core import fileio
from brain.core.catalog import Catalog, Entry, is_note_path
from brain.core.ids import is_valid_id
from brain.core.links import body_links, property_links
from brain.core.lock import vault_lock
from brain.core.note import Note
from brain.core.types import Registry
from brain.core.validate import valid_on
from brain.history import changelog, state
from brain.index.store import SECRET_METADATA, _relation_for, _sensitivity
from brain.read import reader
from brain.read.purpose import denied
from brain.read.reader import LinkInfo, ReadResult
from brain.read.visibility import TITLE_ONLY_FIELDS, Access, Visibility, visibility, withheld_reason
from brain.secrets.notes import decrypt_note, is_encrypted
from brain.write.edit import locate


def _notes_on(root: Path, on: dt.date) -> tuple[dict[str, Note], dict[str, Note], dict[str, Note]]:
    versions: dict[str, Note] = {}
    latest: dict[str, Note] = {}
    latest_by_id: dict[str, Note] = {}
    dates_by_id: dict[str, dt.date] = {}
    baseline, baseline_versions = state.load_baseline(root)
    if baseline is not None:
        for path, sha in baseline_versions.items():
            if (text := state.read_blob(root, sha)) is not None:
                note = latest[path] = Note.parse(text)
                if baseline <= on:
                    versions[path] = note
                if (note_id := _entry(path, note).id) is not None:
                    latest_by_id[note_id] = note
                    dates_by_id[note_id] = baseline
    for change in changelog.read_log(root):
        recorded = dt.datetime.fromisoformat(change.at).date()
        for item in sorted(change.files, key=lambda item: item.after is not None):
            if not is_note_path(item.path) or item.path.startswith("_brain/"):
                continue
            after = Note.parse(item.after) if item.after is not None else None
            touched = after or (Note.parse(item.before) if item.before is not None else None)
            if touched is not None:
                if baseline is None or baseline <= recorded or item.path not in baseline_versions:
                    latest[item.path] = touched
                note_id = _entry(item.path, touched).id
                if note_id is not None and dates_by_id.get(note_id, dt.date.min) <= recorded:
                    latest_by_id[note_id] = touched
                    dates_by_id[note_id] = recorded
            if recorded <= on and (baseline is None or on < baseline or baseline <= recorded):
                if after is None:
                    versions.pop(item.path, None)
                else:
                    versions[item.path] = after

    return versions, latest, latest_by_id


def _fields(note: Note) -> dict[str, Any]:
    return note.fields() if note.frontmatter_error is None else {}


def _entry(path: str, note: Note) -> Entry:
    fields = _fields(note)
    note_id, name = fields.get("id"), fields.get("type")
    return Entry(
        path,
        True,
        note_id if isinstance(note_id, str) and is_valid_id(note_id) else None,
        str(fields.get("title") or Path(path).stem),
        name if isinstance(name, str) else None,
    )


def _level(note: Note, registry: Registry, access: Access) -> tuple[str, Visibility]:
    fields = _fields(note)
    type_name = fields.get("type")
    typedef = registry[type_name] if isinstance(type_name, str) and type_name in registry else None
    sensitivity = _sensitivity(fields, typedef)
    if is_encrypted(note):
        return "confidential", Visibility.TITLE if access.note_key is None else visibility(
            "confidential", access
        )
    return sensitivity, visibility(sensitivity, access)


def read_note(
    root: Path,
    registry: Registry,
    ref: str,
    *,
    on: dt.date,
    depth: str,
    section: str | None,
    access: Access,
    purpose: str | None,
) -> ReadResult:
    if depth == "section" and not section:
        return reader._fail("no-section", "Section depth needs a heading.", "Pass --section.")
    if on > dt.date.today():
        return reader._fail(
            "future-date", "That day is in the future.", "Use today or an earlier date."
        )
    with vault_lock(root):
        versions, latest, latest_by_id = _notes_on(root, on)
        current = Catalog.scan(root)
        historical = Catalog(_entry(path, note) for path, note in versions.items())
        path, problem = locate(historical, ref)
        if path is None and problem is not None and problem.code != "ambiguous":
            current_path, _ = locate(current, ref)
            if current_path and (note_id := current.id_for_path(current_path)):
                path = historical.path_for_id(note_id)
        if path is None:
            if problem is not None and problem.code == "ambiguous":
                return ReadResult(ok=False, issues=[problem])
            return reader._fail(
                "no-version",
                "No recorded version exists on that day.",
                "Check the date or try the note ID.",
            )

        levels = {}
        for name, note in versions.items():
            entry = historical.get(name)
            assert entry is not None
            current_path = (current.path_for_id(entry.id) if entry.id else None) or name
            guards = [note]
            recent = latest_by_id.get(entry.id) if entry.id else latest.get(name)
            if recent is not None:
                guards.append(recent)
            if (
                current.get(current_path)
                and (text := fileio.read_text(root, current_path)) is not None
            ):
                guards.append(Note.parse(text))
            if any(denied(_fields(guard).get("use_limits"), purpose) for guard in guards):
                continue
            levels[name] = max(
                (_level(guard, registry, access) for guard in guards),
                key=lambda pair: (Visibility.FULL, Visibility.META, Visibility.TITLE).index(
                    pair[1]
                ),
            )

    if path not in levels:
        return reader._fail(
            "use-limit",
            "The note is unavailable for this purpose.",
            "Provide an allowed purpose or ask the vault owner.",
        )
    note = versions[path]
    entry = _entry(path, note)
    sensitivity, level = levels[path]
    result = ReadResult(
        True,
        path,
        entry.id,
        entry.title,
        entry.type,
        sensitivity,
        depth,
        withheld=withheld_reason(level),
    )
    fields = _fields(note)
    if level is Visibility.TITLE:
        result.properties = {key: fields[key] for key in TITLE_ONLY_FIELDS if key in fields}
        return result
    if level is Visibility.META:
        result.properties = {key: fields[key] for key in SECRET_METADATA if key in fields}
        return result
    if is_encrypted(note):
        assert access.note_key is not None
        note = decrypt_note(note, access.note_key)
        fields = _fields(note)
    if not valid_on(fields, on):
        return reader._fail(
            "outside-validity",
            "The note was outside its validity range on that day.",
            "Choose a day within valid_from and valid_to.",
        )
    result.properties = fields
    for source, source_note in versions.items():
        if source != path and (
            levels.get(source, (None, None))[1] is not Visibility.FULL or is_encrypted(source_note)
        ):
            continue
        source_note = note if source == path else source_note
        source_fields = _fields(source_note)
        type_name = source_fields.get("type")
        typedef = (
            registry[type_name] if isinstance(type_name, str) and type_name in registry else None
        )
        for link in (*property_links(source_fields), *body_links(source_note.body)):
            if link.is_self_link:
                continue
            resolved = historical.resolve(link, source)
            target = historical.get(resolved.path) if resolved.path else None
            relation = _relation_for(link, typedef)
            if source == path and (target is None or target.path in levels):
                result.links_out.append(
                    LinkInfo(
                        relation,
                        link.field,
                        link.target,
                        resolved.path,
                        resolved.status.value,
                        target.title if target else None,
                    )
                )
            elif source != path and resolved.path == path:
                result.links_in.append(
                    LinkInfo(
                        relation,
                        link.field,
                        link.target,
                        source,
                        resolved.status.value,
                        _entry(source, source_note).title,
                    )
                )
    return reader.with_body(result, note.body, section)
