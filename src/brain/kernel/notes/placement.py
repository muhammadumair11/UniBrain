"""Where a new note goes.

Placement is decided by the note's **type**, so there is one right place for everything and
the AI never chooses a folder.

* Folder and file name come from the type's ``folder`` and ``filename`` patterns, with
  placeholders ``{title}``, ``{date}``, ``{time}`` and ``{year}``.
* ``{date}`` is the note's own ``date`` field when it has one (a journal entry for last Monday
  goes under last Monday), otherwise the creation date. ``{time}`` is the creation time (HHMM).
* Names are made safe on **Windows and macOS** and for **Obsidian links**: characters that are
  illegal in file names (``\\ / : * ? " < > |``) or that break links (``# ^ [ ]``) become
  spaces; Windows reserved names (``CON``, ``NUL``, ``COM1``…) get a suffix; trailing dots and
  spaces are removed; names are kept short enough for Windows paths.
* A name already taken (ignoring case, as both file systems do) gets the first free suffix:
  ``Plan 2.md``, ``Plan 3.md``. The result is deterministic.
"""

from __future__ import annotations

import datetime as dt
import posixpath
import re
from collections.abc import Callable, Mapping
from typing import Any

from brain.kernel.types import TypeDef

MAX_NAME_LENGTH = 100
_UNSAFE = re.compile(r'[\\/:*?"<>|#^\[\]\x00-\x1f\x7f]')
_SPACES = re.compile(r"\s+")
_WINDOWS_RESERVED = {"con", "prn", "aux", "nul"} | {
    f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10)
}


class PlacementError(ValueError):
    pass


def safe_name(text: str) -> str:
    """A file or folder name that works on Windows, macOS and in Obsidian links."""
    name = _SPACES.sub(" ", _UNSAFE.sub(" ", text)).strip()
    name = name.rstrip(". ").lstrip(". ")
    if len(name) > MAX_NAME_LENGTH:
        name = name[:MAX_NAME_LENGTH].rstrip(". ")
    if name.split(".")[0].casefold() in _WINDOWS_RESERVED:
        name = f"{name}_"
    return name


def _date_for(fields: Mapping[str, Any], now: dt.datetime) -> dt.date:
    value = fields.get("decided_on") if fields.get("type") == "decision" else fields.get("date")
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return now.date()


def _fill(pattern: str, fields: Mapping[str, Any], now: dt.datetime, *, is_folder: bool) -> str:
    title = fields.get("title")
    when = _date_for(fields, now)
    values = {
        "date": when.isoformat(),
        "year": f"{when.year:04d}",
        "time": now.strftime("%H%M"),
        "title": safe_name(title) if isinstance(title, str) else "",
    }
    if "{title}" in pattern and not values["title"]:
        raise PlacementError("this type names notes after their title; give the note a title")
    filled = pattern
    for key, value in values.items():
        filled = filled.replace("{" + key + "}", value)
    if is_folder:
        parts = [safe_name(part) for part in filled.split("/")]
        if any(not part for part in parts):
            raise PlacementError(f"folder {filled!r} has an empty part")
        return "/".join(parts)
    name = safe_name(filled)
    if not name:
        raise PlacementError("the file name would be empty; give the note a title")
    return name


def place(
    typedef: TypeDef,
    fields: Mapping[str, Any],
    now: dt.datetime,
    exists: Callable[[str], bool],
) -> str:
    """The vault-relative path for a new note. `exists` answers for a path, ignoring case."""
    folder = _fill(typedef.folder, fields, now, is_folder=True)
    stem = _fill(typedef.filename, fields, now, is_folder=False)
    candidate = posixpath.join(folder, f"{stem}.md")
    number = 2
    while exists(candidate):
        candidate = posixpath.join(folder, f"{stem} {number}.md")
        number += 1
    return candidate
