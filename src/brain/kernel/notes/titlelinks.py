"""Turn links written by title into links Obsidian resolves.

Obsidian resolves `[[Name]]` by file name. Some types put a date in the file name, such as
`2026-11-30 Coffee with Ali.md`, so a link written by the note's title, `[[Coffee with Ali]]`,
would not resolve in Obsidian or in the engine. When such a link resolves to nothing and exactly
one note has that title, the engine writes it as `[[2026-11-30 Coffee with Ali|Coffee with
Ali]]`: it resolves everywhere and still reads as the title. Links that already resolve, and
titles shared by several notes, are left exactly as written (never guessed).
"""

from __future__ import annotations

import posixpath
from collections import defaultdict
from dataclasses import replace
from typing import Any

from brain.kernel.notes.catalog import Catalog, ResolutionStatus
from brain.kernel.notes.links import Link, LinkKind, rewrite_links


def title_index(catalog: Catalog) -> dict[str, list[str]]:
    """Each note title, case-folded, with the paths of the notes that carry it."""
    found: dict[str, list[str]] = defaultdict(list)
    for entry in catalog.notes():
        if entry.title:
            found[entry.title.casefold()].append(entry.path)
    return dict(found)


class TitleLinks:
    """Rewrites title links against one catalog."""

    def __init__(self, catalog: Catalog, from_path: str | None = None) -> None:
        self.catalog = catalog
        self.from_path = from_path
        self.titles = title_index(catalog)

    def shared(self, title: str) -> list[str]:
        """The notes that share `title`, when there is more than one."""
        paths = self.titles.get(title.casefold(), [])
        return paths if len(paths) > 1 else []

    def canonical(self, link: Link) -> Link | None:
        if link.kind is not LinkKind.WIKI or link.is_self_link:
            return None
        if self.catalog.resolve(link, self.from_path).status is not ResolutionStatus.MISSING:
            return None
        paths = self.titles.get(link.target.casefold(), [])
        if len(paths) != 1:
            return None
        path = paths[0]
        stem = posixpath.basename(path)[:-3]
        named = self.catalog.resolve(stem, self.from_path)
        target = stem if named.status is ResolutionStatus.RESOLVED else path[:-3]
        return replace(link, target=target, alias=link.alias if link.alias else link.target)

    def text(self, text: str, *, body: bool = True, skip: frozenset[str] = frozenset()) -> str:
        """Rewrite title links in `text`, leaving links whose target is in `skip` alone."""

        def transform(link: Link) -> Link | None:
            return None if link.target in skip else self.canonical(link)

        return rewrite_links(text, transform, body=body)

    def value(self, value: Any) -> Any:
        """Rewrite title links inside a property value (text, lists and maps)."""
        if isinstance(value, str) and "[[" in value:
            return self.text(value, body=False)
        if isinstance(value, list):
            return [self.value(item) for item in value]
        if isinstance(value, dict):
            return {key: self.value(item) for key, item in value.items()}
        return value
