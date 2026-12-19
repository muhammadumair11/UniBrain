"""Notes: split a Markdown file into frontmatter and body, and write it back exactly.

Guarantees
----------
* **Unchanged notes round-trip byte for byte.** Parsing keeps the original text of every part
  (byte-order mark, fences, frontmatter, body, newline style), and rendering joins them back.
  Reading the frontmatter data never marks a note as changed.
* **Field edits are surgical.** Setting or deleting one top-level field rewrites only that
  field's lines. Every other line, including comments, timestamps such as
  ``2026-10-20T20:31:06.476Z``, numbers such as ``001`` and unusual indentation, stays
  identical. A full YAML re-dump would silently change those, so it is never used.
* **Newline style is preserved.** A note written with Windows ``\\r\\n`` endings keeps them,
  including in edited lines.

Obsidian rules followed: frontmatter exists only when the very first line is ``---`` and a
later line is ``---``; otherwise the whole file is body.
"""

from __future__ import annotations

import datetime as dt
import io
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import YAMLError
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

from brain.kernel.blocks.yaml_text import parse_roundtrip, roundtrip_yaml

BOM = "﻿"
_FENCE = "---"
_SEQ_AT_COLUMN_0 = re.compile(r"^- ", re.MULTILINE)


class FrontmatterError(ValueError):
    """The frontmatter cannot be read as a YAML mapping. `line` is 1-based within the file."""

    def __init__(self, message: str, line: int | None = None) -> None:
        super().__init__(message if line is None else f"line {line}: {message}")
        self.line = line


class FrontmatterState(Enum):
    NONE = "none"  # no frontmatter
    PRESENT = "present"  # opening and closing fence found
    UNCLOSED = "unclosed"  # starts with '---' but never closes; Obsidian treats it as body


def _split_lines(text: str) -> list[str]:
    """Split keeping line endings, so ''.join(result) == text."""
    return text.splitlines(keepends=True)


def _strip_eol(line: str) -> str:
    return line.rstrip("\r\n")


def _is_fence(line: str) -> bool:
    return _strip_eol(line).rstrip(" \t") == _FENCE


@dataclass
class Note:
    """A note as text parts. ``render()`` joins them back unchanged."""

    bom: str = ""
    opening: str = ""  # the first '---' line including its line ending
    frontmatter_text: str = ""  # raw text between the fences, original line endings
    closing: str = ""  # the closing '---' line including its line ending (may lack one at EOF)
    body: str = ""
    state: FrontmatterState = FrontmatterState.NONE
    newline: str = "\n"
    _data: CommentedMap | None = field(default=None, repr=False, compare=False)
    _error: FrontmatterError | None = field(default=None, repr=False, compare=False)
    _parsed: bool = field(default=False, repr=False, compare=False)

    # ----------------------------------------------------------------- parse / render

    @classmethod
    def parse(cls, text: str) -> Note:
        bom = BOM if text.startswith(BOM) else ""
        rest = text[len(bom) :]
        newline = "\r\n" if "\r\n" in rest else "\n"
        lines = _split_lines(rest)

        if not lines or not _is_fence(lines[0]) or not lines[0].endswith(("\n", "\r")):
            state = (
                FrontmatterState.UNCLOSED
                if lines and _is_fence(lines[0])
                else FrontmatterState.NONE
            )
            return cls(bom=bom, body=rest, state=state, newline=newline)

        for index in range(1, len(lines)):
            if _is_fence(lines[index]):
                return cls(
                    bom=bom,
                    opening=lines[0],
                    frontmatter_text="".join(lines[1:index]),
                    closing=lines[index],
                    body="".join(lines[index + 1 :]),
                    state=FrontmatterState.PRESENT,
                    newline=newline,
                )
        return cls(bom=bom, body=rest, state=FrontmatterState.UNCLOSED, newline=newline)

    def render(self) -> str:
        return self.bom + self.opening + self.frontmatter_text + self.closing + self.body

    @property
    def has_frontmatter(self) -> bool:
        return self.state is FrontmatterState.PRESENT

    # ----------------------------------------------------------------- reading fields

    def _load(self) -> None:
        if self._parsed:
            return
        self._parsed = True
        self._data, self._error = None, None
        if not self.has_frontmatter:
            self._data = CommentedMap()
            return
        try:
            loaded = parse_roundtrip(self.frontmatter_text.replace("\r\n", "\n"))
        except YAMLError as exc:
            mark = getattr(exc, "problem_mark", None)
            line = None if mark is None else mark.line + 2  # +1 for 1-based, +1 for the fence
            self._error = FrontmatterError(f"frontmatter is not valid YAML: {exc}", line)
            return
        if loaded is None:
            self._data = CommentedMap()
        elif isinstance(loaded, CommentedMap):
            bad = _first_non_scalar_key(loaded)
            if bad is not None:
                self._error = FrontmatterError(
                    f"field names must be plain text, found {bad!r}; an unquoted template "
                    "placeholder such as {{title}} causes this. Quote the value",
                )
                return
            self._data = loaded
        else:
            self._error = FrontmatterError(
                f"frontmatter must be a mapping of fields, found {type(loaded).__name__}"
            )

    @property
    def frontmatter_error(self) -> FrontmatterError | None:
        """The parse problem, if any. Reading it never raises."""
        self._load()
        return self._error

    def can_edit_lines(self) -> bool:
        """Whether individual fields can be changed without dumping the whole mapping."""
        return _line_editable(self._require_data())

    def _require_data(self) -> CommentedMap:
        self._load()
        if self._error is not None:
            raise self._error
        assert self._data is not None
        return self._data

    def keys(self) -> list[str]:
        return [str(key) for key in self._require_data()]

    def get(self, key: str, default: Any = None) -> Any:
        """The field's value as plain Python (str, int, float, bool, None, date, list, dict)."""
        data = self._require_data()
        return to_plain(data[key]) if key in data else default

    def fields(self) -> dict[str, Any]:
        return {str(key): to_plain(value) for key, value in self._require_data().items()}

    # ----------------------------------------------------------------- editing fields

    def set(self, key: str, value: Any, *, first: bool = False) -> bool:
        """Set a top-level field. Returns False when the value was already equal (no change).

        Only the lines of this field change; a new field goes at the end, or at the start with
        `first`. A note without frontmatter gains a frontmatter block. Raises
        FrontmatterError if the existing frontmatter cannot be read.
        """
        if self.state is FrontmatterState.UNCLOSED:
            raise FrontmatterError("frontmatter is not closed with '---'; fix it before editing")
        snapshot = (self.opening, self.closing, self.state, self.frontmatter_text)
        try:
            return self._set(key, value, first=first)
        except FrontmatterError:
            self.opening, self.closing, self.state, self.frontmatter_text = snapshot
            self._parsed = False
            raise

    def _set(self, key: str, value: Any, *, first: bool = False) -> bool:
        if not self.has_frontmatter:
            self.opening, self.closing = _FENCE + self.newline, _FENCE + self.newline
            self.state = FrontmatterState.PRESENT
            self.frontmatter_text = ""
            self._parsed = False

        data = self._require_data()
        if key in data and to_plain(data[key]) == to_plain(value) and _same_kind(data[key], value):
            return False

        if not _line_editable(data):
            fields = {str(k): to_plain(v) for k, v in data.items()}
            fields[key] = value
            self._commit_edit(self._dump_mapping(fields), key, value)
            return True

        block = self._dump_mapping({key: value})
        lines = _split_lines(self.frontmatter_text)
        if key in data:
            start, end = self._field_span(data, key, lines)
            lines[start:end] = [block]
        else:
            if first:
                lines.insert(0, block)
            else:
                lines.append(block)
        self._commit_edit("".join(lines), key, value)
        return True

    def delete(self, key: str) -> bool:
        """Remove a top-level field. Returns False if it was not there."""
        data = self._require_data()
        if key not in data:
            return False
        if not _line_editable(data):
            fields = {str(k): to_plain(v) for k, v in data.items() if k != key}
            self._commit_edit(self._dump_mapping(fields) if fields else "", key, _DELETED)
            return True
        lines = _split_lines(self.frontmatter_text)
        start, end = self._field_span(data, key, lines)
        del lines[start:end]
        self._commit_edit("".join(lines), key, _DELETED)
        return True

    def _commit_edit(self, text: str, key: str, expected: Any) -> None:
        """Apply new frontmatter text, then re-read it and roll back if it is not exactly right."""
        before = self.frontmatter_text
        self.frontmatter_text = text
        self._parsed = False
        self._load()
        ok = self._error is None and self._data is not None
        if ok and self._data is not None:
            if expected is _DELETED:
                ok = key not in self._data
            else:
                ok = key in self._data and to_plain(self._data[key]) == to_plain(expected)
        if not ok:
            self.frontmatter_text = before
            self._parsed = False
            raise FrontmatterError(
                f"editing {key!r} would produce invalid frontmatter; not changed"
            )

    def _field_span(self, data: CommentedMap, key: str, lines: list[str]) -> tuple[int, int]:
        """Line range [start, end) of a field's block, excluding trailing comments and blanks.

        A comment or blank line directly before the next field usually belongs to that next
        field, so it is kept when this field is replaced or deleted. Comments are only those
        starting at column 0, which can never be inside an indented value.
        """
        keys = list(data)
        index = keys.index(key)
        start = data.lc.key(key)[0]
        end = data.lc.key(keys[index + 1])[0] if index + 1 < len(keys) else len(lines)
        while end - 1 > start and _is_comment_or_blank(lines[end - 1]):
            end -= 1
        return start, end

    def _dump_mapping(self, fields: Mapping[str, Any]) -> str:
        yaml = roundtrip_yaml()
        if _SEQ_AT_COLUMN_0.search(self.frontmatter_text.replace("\r\n", "\n")):
            yaml.indent(mapping=2, sequence=2, offset=0)
        else:
            yaml.indent(mapping=2, sequence=4, offset=2)  # Obsidian's own list style
        stream = io.StringIO()
        try:
            yaml.dump({key: _prepare(value) for key, value in fields.items()}, stream)
        except YAMLError as exc:
            raise FrontmatterError(f"value cannot be written as a property: {exc}") from exc
        text = stream.getvalue()
        return text.replace("\n", self.newline) if self.newline != "\n" else text


_DELETED = object()


def _line_editable(data: CommentedMap) -> bool:
    """Line surgery needs block style with every field starting on its own line."""
    if data.fa.flow_style():
        return False
    lines = [data.lc.key(key)[0] for key in data]
    return len(lines) == len(set(lines))


def _first_non_scalar_key(value: Any) -> Any:
    """The first mapping key, at any depth, that is itself a mapping or list."""
    if isinstance(value, Mapping):
        for key, item in value.items():
            if isinstance(key, Mapping | list | tuple):
                return key
            found = _first_non_scalar_key(item)
            if found is not None:
                return found
    elif isinstance(value, list | tuple):
        for item in value:
            found = _first_non_scalar_key(item)
            if found is not None:
                return found
    return None


def _is_comment_or_blank(line: str) -> bool:
    stripped = _strip_eol(line)
    return stripped.strip() == "" or stripped.startswith("#")


def _prepare(value: Any) -> Any:
    """Make new values look the way Obsidian writes them: links in double quotes."""
    if isinstance(value, str) and "[[" in value:
        return DoubleQuotedScalarString(value)
    if isinstance(value, list | tuple):
        return [_prepare(item) for item in value]
    if isinstance(value, Mapping):
        return {key: _prepare(item) for key, item in value.items()}
    return value


def _same_kind(old: Any, new: Any) -> bool:
    """Equal plain values can still differ in type (True vs 1, '1' vs 1)."""
    return type(to_plain(old)) is type(to_plain(new))


def to_plain(value: Any) -> Any:
    """Convert ruamel's round-trip types to plain Python types."""
    if isinstance(value, CommentedMap | dict):
        return {str(key): to_plain(item) for key, item in value.items()}
    if isinstance(value, CommentedSeq | list | tuple):
        return [to_plain(item) for item in value]
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value)
    if isinstance(value, str):
        return str(value)
    if isinstance(value, dt.datetime):
        return dt.datetime(
            value.year,
            value.month,
            value.day,
            value.hour,
            value.minute,
            value.second,
            value.microsecond,
            value.tzinfo,
        )
    if isinstance(value, dt.date):
        return dt.date(value.year, value.month, value.day)
    return value
