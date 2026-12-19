"""Validate new migration relationships in the planned graph and again at approval."""

from typing import Any

from brain.agency.policy import PolicyError
from brain.history.changelog import FileChange
from brain.index.store import Index
from brain.kernel.access.purpose import denied
from brain.kernel.io.fileio import read_text
from brain.kernel.notes.catalog import Catalog, Entry
from brain.kernel.notes.links import property_links
from brain.kernel.notes.note import Note
from brain.kernel.types import Registry
from brain.kernel.types.resolve import load_registry


def _restricted(fields: dict[str, Any], registry: Registry) -> bool:
    kind = registry.types.get(str(fields.get("type")))
    return (
        not kind
        or fields.get("sensitivity", kind.sensitivity_default.value) not in ("public", "personal")
        or bool(fields.get("encrypted"))
        or denied(fields.get("use_limits"), None)
    )


def guard_links(index: Index, registry: Registry | None, files: list[FileChange]) -> None:
    """No metadata-only links to unavailable notes, including within a new batch."""
    registry = registry or load_registry(index.root)
    planned = {f.path: Note.parse(f.after or "").fields() for f in files}
    entries = dict(index.catalog(registry).entries)
    for path, fields in planned.items():
        entries[path.casefold()] = Entry(
            path, True, fields.get("id"), str(fields.get("title", "")), fields.get("type")
        )
    view = Catalog(list(entries.values()), [])
    for change in files:
        previous = property_links(Note.parse(change.before or "").fields())
        for link in property_links(planned[change.path]):
            if link in previous:
                continue
            target = view.resolve(link, change.path).path
            if not target or not target.endswith(".md"):
                raise PolicyError("Migration links need a unique, readable record.")
            destination = planned.get(target)
            if destination is None:
                destination = Note.parse(read_text(index.root, target) or "").fields()
            if _restricted(destination, registry):
                raise PolicyError("The migration link target is unavailable.")
