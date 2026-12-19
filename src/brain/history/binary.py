"""Versioned binary references in otherwise backward-compatible change records."""

from pathlib import Path

from brain.kernel.io import fileio
from brain.kernel.io.binary import FsBinaryStore, blob_digest, current_reference, safe_target
from brain.kernel.notes.catalog import Catalog
from brain.kernel.notes.links import body_links, property_links
from brain.kernel.notes.note import Note


def is_binary(before: str | None, after: str | None) -> bool:
    """Whether a change refers to immutable binary objects rather than note text."""
    return blob_digest(before) is not None or blob_digest(after) is not None


def current(root: Path, path: str, before: str | None, after: str | None) -> str | None:
    """Read an optimistic comparison value without decoding binary files as UTF-8."""
    if is_binary(before, after):
        return current_reference(root, path)
    return fileio.read_text(root, path)


def write(root: Path, path: str, before: str | None, after: str | None) -> None:
    """Apply one binary file change; immutable recovery objects remain retained."""
    target = safe_target(root, path)
    digest = blob_digest(after)
    if after is not None and digest is None:
        raise ValueError("A binary attachment needs an immutable object reference.")
    if digest is not None:
        store = FsBinaryStore(root)
        if target.exists():
            store.replace(digest, path)
        else:
            store.publish(digest, path)
    elif target.exists():
        target.unlink()


def still_referenced(root: Path, path: str, removing: set[str]) -> bool:
    """Keep a visible attachment required by another live record when undoing an import."""
    catalog = Catalog.scan(root)
    for entry in catalog.notes():
        if entry.path in removing:
            continue
        text = fileio.read_text(root, entry.path)
        if text is None:
            continue
        note = Note.parse(text)
        links = [*property_links(note.fields()), *body_links(note.body)]
        if any(catalog.resolve(link, from_path=entry.path).path == path for link in links):
            return True
    return False
