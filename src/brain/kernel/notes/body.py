"""Editing a note's body by heading: replace a section, or append a dated entry.

Only the targeted section changes; everything else in the body stays byte for byte. Headings
inside code blocks are not headings. A section runs from its heading to the next heading of the
same or a higher level. When two headings have the same text, the edit is refused rather than
guessing which one was meant.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")


class SectionError(ValueError):
    pass


@dataclass(frozen=True)
class Heading:
    line: int  # index into the body's lines
    level: int
    text: str


def _lines(body: str) -> list[str]:
    return body.splitlines(keepends=True)


def _newline(body: str) -> str:
    return "\r\n" if "\r\n" in body else "\n"


def headings(body: str) -> list[Heading]:
    found: list[Heading] = []
    fence: str | None = None
    for index, line in enumerate(_lines(body)):
        bare = line.rstrip("\r\n")
        stripped = bare.strip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            fence = None if fence == marker else (fence or marker)
            continue
        if fence is None:
            match = _HEADING.match(bare)
            if match:
                found.append(Heading(index, len(match.group(1)), match.group(2).strip()))
    return found


def _find(body: str, heading: str) -> tuple[Heading, int] | None:
    """The heading and the line where its section ends (exclusive)."""
    all_headings = headings(body)
    matches = [h for h in all_headings if h.text == heading.strip().lstrip("#").strip()]
    if len(matches) > 1:
        raise SectionError(
            f"there are {len(matches)} headings called '{heading}'; rename one first"
        )
    if not matches:
        return None
    target = matches[0]
    end = next(
        (h.line for h in all_headings if h.line > target.line and h.level <= target.level),
        len(_lines(body)),
    )
    return target, end


def section_text(body: str, heading: str) -> str | None:
    found = _find(body, heading)
    if found is None:
        return None
    target, end = found
    return "".join(_lines(body)[target.line + 1 : end]).strip("\r\n")


def _block(text: str, newline: str, *, followed: bool) -> list[str]:
    content = text.replace("\r\n", "\n").strip("\n")
    lines: list[str] = []
    if content:
        lines.append(newline)
        lines += [line + newline for line in content.split("\n")]
    if followed:
        lines.append(newline)
    return lines


def restore_headings(body: str, names: tuple[str, ...]) -> str:
    """Insert missing template headings in place without moving existing prose."""
    lines = _lines(body)
    newline = _newline(body)
    outline = [h for h in headings(body) if h.level <= 2]
    present = [h.text for h in outline]
    if present != [name for name in names if name in present]:
        raise SectionError("Resolve unexpected or out-of-order headings before enriching.")
    position = len(lines)
    for name in reversed(names):
        if name in present:
            position = outline[present.index(name)].line
        else:
            prefix = newline if position and lines[position - 1].strip() else ""
            if position and not lines[position - 1].endswith(("\n", "\r")):
                prefix += newline
            lines.insert(position, f"{prefix}## {name}{newline}{newline}")
    return "".join(lines)


def replace_section(
    body: str, heading: str, text: str, *, create: bool = False, level: int = 2
) -> str:
    """Replace the text under `heading`. With `create`, add the section at the end if missing."""
    newline = _newline(body)
    lines = _lines(body)
    found = _find(body, heading)
    if found is None:
        if not create:
            raise SectionError(f"there is no heading '{heading}'; pass create to add it")
        if lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += newline
        if lines and lines[-1].strip():
            lines.append(newline)
        lines.append(f"{'#' * level} {heading.strip()}{newline}")
        lines += _block(text, newline, followed=False)
        return "".join(lines)
    target, end = found
    followed = end < len(lines)
    lines[target.line + 1 : end] = _block(text, newline, followed=followed)
    if not followed and lines and not lines[-1].endswith(("\n", "\r")):
        lines[-1] += newline
    return "".join(lines)


def append_entry(body: str, heading: str, entry_title: str, text: str, *, level: int = 2) -> str:
    """Add `text` under a dated sub-heading (`entry_title`) at the end of a section.

    If the section already has that sub-heading, the text is added to it. The section is created
    at the end of the note if it doesn't exist.
    """
    current = section_text(body, heading)
    if current is None:
        return replace_section(
            body,
            heading,
            f"{'#' * (level + 1)} {entry_title}\n\n{text.strip()}",
            create=True,
            level=level,
        )
    sub_heading = f"{'#' * (level + 1)} {entry_title}"
    content = current.replace("\r\n", "\n")
    subs = [h for h in headings(content) if h.level == level + 1 and h.text == entry_title]
    if subs:
        parts = content.split("\n")
        start = subs[0].line
        end = next(
            (h.line for h in headings(content) if h.line > start and h.level <= level + 1),
            len(parts),
        )
        block = "\n".join(parts[start:end]).rstrip("\n") + f"\n\n{text.strip()}"
        parts[start:end] = (block + ("\n" if end < len(parts) else "")).split("\n")
        new_content = "\n".join(parts)
    else:
        new_content = (
            content.rstrip("\n") + "\n\n" if content.strip() else ""
        ) + f"{sub_heading}\n\n{text.strip()}"
    return replace_section(body, heading, new_content)
