"""Match names from a text to the owner's person records .

Every capture skill sends the names it finds. Each name comes back with a status:

- `known`: exactly one person has this title or alias;
- `likely`: exactly one person has this first name or surname; confirm in a word if unsure;
- `ambiguous`: several people fit; the candidates are listed and nobody is guessed;
- `similar`: no match, but close spellings exist (a typo?); ask before linking;
- `unknown`: nobody fits; ask who this is.

Matching ignores case, accents and titles such as "Dr" or "Prof.". Only people the session may
see are matched: titles of confidential people are visible as elsewhere, their aliases
are not, and records whose use limits forbid the purpose are left out.
"""

from __future__ import annotations

import difflib
import json
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from brain.core.types import Registry
from brain.index.store import open_index
from brain.read.purpose import denied
from brain.read.visibility import LOCKED, Access, Visibility, visibility

Status = Literal["known", "likely", "ambiguous", "similar", "unknown"]
HONORIFICS = frozenset({"dr", "prof", "professor", "mr", "mrs", "ms", "miss", "mx", "sir"})
SIMILAR = 0.82  # spelling similarity that counts as a possible typo
MAX_NAMES = 100


def fold(text: str) -> str:
    """Lower case, no accents, no titles, single spaces."""
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(char for char in plain if not unicodedata.combining(char)).casefold()
    words = [word.strip(".,") for word in plain.split()]
    while len(words) > 1 and words[0] in HONORIFICS:
        words = words[1:]
    return " ".join(word for word in words if word)


@dataclass(frozen=True)
class Person:
    title: str
    path: str
    name: str  # folded title
    aliases: tuple[str, ...]  # folded aliases


@dataclass
class Resolution:
    name: str
    status: Status
    candidates: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "status": self.status, "candidates": self.candidates}


def _people(root: Path, registry: Registry, access: Access, purpose: str | None) -> list[Person]:
    found = []
    with open_index(root, registry) as db:
        aliases: dict[str, list[str]] = {}
        for row in db.execute("SELECT path, alias FROM aliases"):
            aliases.setdefault(row["path"], []).append(row["alias"])
        rows = db.execute(
            "SELECT path, title, sensitivity, frontmatter FROM notes WHERE type = 'person'"
        )
        for row in rows:
            level = visibility(row["sensitivity"], access)
            if level is Visibility.META:
                continue
            fields = json.loads(row["frontmatter"] or "{}")
            if purpose is not None and denied(fields.get("use_limits"), purpose):
                continue
            shown = aliases.get(row["path"], []) if level is Visibility.FULL else []
            found.append(
                Person(
                    row["title"],
                    row["path"],
                    fold(row["title"]),
                    tuple(fold(alias) for alias in shown),
                )
            )
    return sorted(found, key=lambda person: person.path)


def _candidate(person: Person, how: str, score: float = 1.0) -> dict[str, Any]:
    return {"title": person.title, "path": person.path, "how": how, "score": round(score, 3)}


def _settle(name: str, matches: list[Person], how: str, single: Status) -> Resolution | None:
    if not matches:
        return None
    candidates = [_candidate(person, how) for person in matches]
    return Resolution(name, single if len(matches) == 1 else "ambiguous", candidates)


def _resolve(name: str, people: list[Person]) -> Resolution:
    wanted = fold(name)
    if not wanted:
        return Resolution(name, "unknown")
    found = _settle(name, [p for p in people if p.name == wanted], "title", "known")
    found = found or _settle(name, [p for p in people if wanted in p.aliases], "alias", "known")
    if found:
        return found
    words = wanted.split()
    if len(words) == 1:
        first = [p for p in people if p.name.split()[0] == wanted]
        last = [p for p in people if len(p.name.split()) > 1 and p.name.split()[-1] == wanted]
        found = _settle(
            name, first + [p for p in last if p not in first], "first or last name", "likely"
        )
        if found:
            return found
    scored = sorted(
        (
            (difflib.SequenceMatcher(None, wanted, candidate).ratio(), person)
            for person in people
            for candidate in (person.name, *person.aliases)
        ),
        key=lambda item: (-item[0], item[1].path),
    )
    close: dict[str, dict[str, Any]] = {}
    for score, person in scored:
        if score >= SIMILAR and person.path not in close:
            close[person.path] = _candidate(person, "similar spelling", score)
    if close:
        return Resolution(name, "similar", list(close.values())[:3])
    return Resolution(name, "unknown")


def resolve_people(
    root: Path,
    registry: Registry,
    names: list[str],
    *,
    access: Access = LOCKED,
    purpose: str | None = None,
) -> list[Resolution]:
    """Resolve each name in `names` against the person records the session may see."""
    if len(names) > MAX_NAMES:
        raise ValueError(f"Resolve at most {MAX_NAMES} names at a time.")
    people = _people(root, registry, access, purpose)
    return [_resolve(name, people) for name in names]
