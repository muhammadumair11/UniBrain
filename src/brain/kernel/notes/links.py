"""Finding links in notes.

Recognised forms, as Obsidian writes them:

* wikilinks: ``[[Note]]``, ``[[Note|alias]]``, ``[[Note#Heading]]``, ``[[Note#^block]]``,
  ``[[Folder/Note]]``, ``[[Note.md]]``, ``[[#Heading in this note]]``, and embeds ``![[...]]``;
* Markdown links to vault files: ``[text](Note.md)``, ``[text](Folder/My%20Note.md#Heading)``,
  and ``![alt](image.png)``. Web addresses (``https:``, ``mailto:`` and so on) are not links
  between notes and are ignored;
* links inside frontmatter values, which become typed relations later.

Links inside code (fenced blocks and inline code) are not links, as in Obsidian.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any
from urllib.parse import quote, unquote

from brain.kernel.types import CAPTURE_EXCERPT

_WIKILINK = re.compile(r"(!?)\[\[([^\[\]\n]*?)\]\]")
_MD_LINK = re.compile(r"(!?)\[([^\[\]\n]*)\]\(([^()\s]+|<[^<>\n]+>)\)")
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_INLINE_CODE = re.compile(r"(`+)(.+?)\1", re.DOTALL)


class LinkKind(Enum):
    WIKI = "wiki"
    MARKDOWN = "markdown"


@dataclass(frozen=True)
class Link:
    """One link. `target` is empty for a link to a heading in the same note."""

    target: str
    heading: str | None = None
    block: str | None = None
    alias: str | None = None
    embed: bool = False
    kind: LinkKind = LinkKind.WIKI
    line: int | None = None  # 1-based line in the body, for body links
    field: str | None = None  # the frontmatter field, for property links

    @property
    def is_self_link(self) -> bool:
        return self.target == ""


def _split_target(raw: str) -> tuple[str, str | None, str | None]:
    """'Note#Heading' -> ('Note', 'Heading', None); 'Note#^abc' -> ('Note', None, 'abc')."""
    target, _, fragment = raw.partition("#")
    target = target.strip()
    if not fragment:
        return target, None, None
    if fragment.startswith("^"):
        return target, None, fragment[1:].strip() or None
    return target, fragment.strip() or None, None


def parse_wikilink(
    inner: str, *, embed: bool = False, line: int | None = None, field: str | None = None
) -> Link:
    """Parse the text between ``[[`` and ``]]``.

    Inside Markdown tables Obsidian escapes the alias bar as ``\\|``, because a plain ``|``
    would end the table cell; both forms mean the same link.
    """
    raw, bar, alias = inner.replace("\\|", "|").partition("|")
    target, heading, block = _split_target(raw)
    return Link(
        target=target,
        heading=heading,
        block=block,
        alias=alias.strip() if bar else None,
        embed=embed,
        kind=LinkKind.WIKI,
        line=line,
        field=field,
    )


def _mask_code(body: str) -> str:
    """Replace code (fenced blocks and inline spans) with spaces, keeping line numbers."""
    out: list[str] = []
    fence: str | None = None
    for line in body.splitlines(keepends=True):
        match = _FENCE_OPEN.match(line)
        if fence is None and match:
            fence = match.group(1)[0] * len(match.group(1))
            out.append(_blank(line))
        elif fence is not None:
            stripped = line.strip()
            if stripped.startswith(fence) and set(stripped) <= {fence[0]}:
                fence = None
            out.append(_blank(line))
        else:
            out.append(line)
    text = "".join(out)
    return _INLINE_CODE.sub(lambda m: _blank(m.group(0)), text)


def _blank(text: str) -> str:
    return "".join(char if char in "\r\n" else " " for char in text)


def body_links(body: str) -> list[Link]:
    """Every link in a note body, in order of appearance."""
    masked = _mask_code(body)
    found: list[tuple[int, Link]] = []
    for match in _WIKILINK.finditer(masked):
        line = masked.count("\n", 0, match.start()) + 1
        found.append(
            (match.start(), parse_wikilink(match.group(2), embed=bool(match.group(1)), line=line))
        )
    for match in _MD_LINK.finditer(masked):
        destination = match.group(3).strip("<>")
        if _SCHEME.match(destination):
            continue
        target, heading, block = _split_target(unquote(destination))
        line = masked.count("\n", 0, match.start()) + 1
        found.append(
            (
                match.start(),
                Link(
                    target=target,
                    heading=heading,
                    block=block,
                    alias=match.group(2) or None,
                    embed=bool(match.group(1)),
                    kind=LinkKind.MARKDOWN,
                    line=line,
                ),
            )
        )
    return [link for _, link in sorted(found, key=lambda item: item[0])]


def property_links(fields: Mapping[str, Any]) -> list[Link]:
    """Wikilinks inside frontmatter values (strings, lists and nested maps)."""
    links: list[Link] = []
    for key, value in fields.items():
        if key == CAPTURE_EXCERPT:
            continue
        for text in _strings(value):
            for match in _WIKILINK.finditer(text):
                links.append(
                    parse_wikilink(match.group(2), embed=bool(match.group(1)), field=str(key))
                )
    return links


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _strings(item)


# ---------------------------------------------------------------------------------- rewriting

# A transform returns a new target, a whole new link (to change the alias too), or None.
LinkTransform = Callable[[Link], "str | Link | None"]


def format_link(link: Link, target: str, *, escaped_bar: bool = False) -> str:
    """Write `link` again with a new target, keeping its heading, block, alias and embed mark."""
    bang = "!" if link.embed else ""
    if link.kind is LinkKind.MARKDOWN:
        destination = quote(target, safe="/")
        if link.heading:
            destination += "#" + quote(link.heading, safe="")
        elif link.block:
            destination += "#^" + quote(link.block, safe="")
        return f"{bang}[{link.alias or ''}]({destination})"
    inner = target
    if link.heading:
        inner += f"#{link.heading}"
    elif link.block:
        inner += f"#^{link.block}"
    if link.alias is not None:
        inner += ("\\|" if escaped_bar else "|") + link.alias
    return f"{bang}[[{inner}]]"


def rewrite_links(text: str, transform: LinkTransform, *, body: bool = True) -> str:
    """Rewrite links in `text`. `transform` returns a new target for a link, or None to keep it.

    Only the links themselves change; every other character stays as it was. In a body, links
    inside code are left alone (they are not links). Property values are plain strings, so
    `body=False` skips Markdown links and code masking.
    """
    masked = _mask_code(text) if body else text
    replacements: list[tuple[int, int, str]] = []
    for match in _WIKILINK.finditer(masked):
        link = parse_wikilink(match.group(2), embed=bool(match.group(1)))
        new = transform(link)
        if new is not None:
            escaped = "\\|" in match.group(2)
            if isinstance(new, Link):
                link, new = new, new.target
            replacements.append(
                (match.start(), match.end(), format_link(link, new, escaped_bar=escaped))
            )
    if body:
        for match in _MD_LINK.finditer(masked):
            destination = match.group(3).strip("<>")
            if _SCHEME.match(destination):
                continue
            target, heading, block = _split_target(unquote(destination))
            link = Link(
                target=target,
                heading=heading,
                block=block,
                alias=match.group(2) or None,
                embed=bool(match.group(1)),
                kind=LinkKind.MARKDOWN,
            )
            new = transform(link)
            if new is not None:
                if isinstance(new, Link):
                    link, new = new, new.target
                replacements.append((match.start(), match.end(), format_link(link, new)))
    result = text
    for start, end, new in sorted(replacements, reverse=True):
        result = result[:start] + new + result[end:]
    return result
