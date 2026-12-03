"""`why <claim>`: the chain of support behind a belief, and where it is weak.

Starting from a claim (or any note), `why` follows its support links (``basis``, which the
claim type declares as ``supported_by``; ``evidenced_by``; ``from_source``) downwards, and
returns the tree. Each node is flagged where the support is weak:

* ``no-support``: a claim that cites nothing;
* ``missing`` / ``ambiguous``: a support link that points nowhere, or to two notes at once;
* ``contradicted``: another claim contradicts it (in either direction: a contradiction puts
  both sides in question);
* ``superseded``: a newer claim replaced it;
* ``cycle``: the support leads back to a claim already on this path (circular reasoning);
* ``hidden``: the note's details aren't visible in this session, so its support isn't
  followed;
* ``too-deep``: the chain goes on past the depth limit.

The summary counts the flags over the whole tree, so "why do I believe this?" can be answered
with "because of these three sources, one of which has since been contradicted". The engine
only walks links; judging whether the support is *good* is the owner's (and the AI's) work.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brain.core.types import Registry
from brain.core.validate import Issue, Severity
from brain.index.store import catalog_from_index, open_index
from brain.read.purpose import denied
from brain.read.visibility import LOCKED, Access, Visibility, visibility, withheld_reason
from brain.write.edit import locate

SUPPORT_RELATIONS = ("supported_by", "evidenced_by", "from_source")
FLAGS = (
    "no-support",
    "missing",
    "ambiguous",
    "contradicted",
    "superseded",
    "cycle",
    "hidden",
    "too-deep",
)


@dataclass
class Support:
    title: str
    path: str | None
    relation: str  # how its parent cites it ("claim" for the root)
    type: str | None = None
    epistemic_status: str | None = None
    confidence: float | None = None
    statement: str | None = None
    flags: list[str] = field(default_factory=list)
    contradicted_by: list[str] = field(default_factory=list)
    superseded_by: list[str] = field(default_factory=list)
    candidates: list[str] = field(default_factory=list)
    withheld: str | None = None
    children: list[Support] = field(default_factory=list)


@dataclass
class WhyResult:
    ok: bool
    tree: Support | None = None
    summary: dict[str, int] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)


def why(
    root: Path,
    registry: Registry,
    ref: str,
    *,
    access: Access = LOCKED,
    max_depth: int = 8,
    purpose: str | None = None,
) -> WhyResult:
    with open_index(root, registry) as db:
        path, problem = locate(catalog_from_index(db), ref)
        if path is None:
            assert problem is not None
            return WhyResult(ok=False, issues=[problem])
        walker = _Walker(db, access, max_depth, purpose)
        if path not in walker.notes:
            return WhyResult(
                ok=False,
                issues=[
                    Issue(
                        Severity.ERROR,
                        "use-limit",
                        None,
                        "The note is unavailable for this purpose.",
                        "Provide an allowed purpose or ask the vault owner about the use limits.",
                    )
                ],
            )
        tree = walker.node(path, "claim", (), 0)
    counts = Counter(flag for node in _all(tree) for flag in node.flags)
    return WhyResult(ok=True, tree=tree, summary={flag: counts.get(flag, 0) for flag in FLAGS})


def _all(node: Support) -> list[Support]:
    found = [node]
    for child in node.children:
        found += _all(child)
    return found


class _Walker:
    def __init__(
        self, db: sqlite3.Connection, access: Access, max_depth: int, purpose: str | None
    ) -> None:
        self.db = db
        self.access = access
        self.max_depth = max_depth
        self.notes = {
            row["path"]: row
            for row in db.execute("SELECT * FROM notes")
            if not denied(json.loads(row["frontmatter"]).get("use_limits"), purpose)
        }

    def _titles(self, paths: list[str]) -> list[str]:
        return [self.notes[p]["title"] for p in sorted(set(paths)) if p in self.notes]

    def node(self, path: str, relation: str, trail: tuple[str, ...], depth: int) -> Support:
        row = self.notes[path]
        level = visibility(row["sensitivity"], self.access)
        support = Support(
            title=row["title"],
            path=path,
            relation=relation,
            type=row["type"],
            withheld=withheld_reason(level),
        )
        if path in trail:
            support.flags.append("cycle")
            return support
        if level is not Visibility.FULL:
            support.flags.append("hidden")
            return support
        fields: dict[str, Any] = json.loads(row["frontmatter"])
        support.epistemic_status = _text(fields.get("epistemic_status"))
        confidence = fields.get("confidence")
        if isinstance(confidence, int | float) and not isinstance(confidence, bool):
            support.confidence = float(confidence)
        support.statement = _text(fields.get("statement"))

        incoming = self.db.execute(
            "SELECT src, relation FROM links WHERE dst = ? AND src != ? ORDER BY src, seq",
            (path, path),
        ).fetchall()
        outgoing = self.db.execute(
            "SELECT relation, target, dst, status, candidates FROM links WHERE src = ?"
            " ORDER BY seq",
            (path,),
        ).fetchall()
        support.contradicted_by = self._titles(
            [
                r["src"]
                for r in incoming
                if r["relation"] == "contradicts" and self._readable(r["src"])
            ]
            + [r["dst"] for r in outgoing if r["relation"] == "contradicts" and r["dst"]]
        )
        support.superseded_by = self._titles(
            [
                r["src"]
                for r in incoming
                if r["relation"] == "supersedes" and self._readable(r["src"])
            ]
        )
        if support.contradicted_by:
            support.flags.append("contradicted")
        if support.superseded_by:
            support.flags.append("superseded")

        cited = [
            r
            for r in outgoing
            if r["relation"] in SUPPORT_RELATIONS and (r["dst"] is None or r["dst"] in self.notes)
        ]
        if not cited and row["type"] == "claim":
            support.flags.append("no-support")
        if cited and depth >= self.max_depth:
            support.flags.append("too-deep")
            return support
        for link in cited:
            if link["status"] != "resolved" or link["dst"] not in self.notes:
                child = Support(
                    title=link["target"],
                    path=None,
                    relation=link["relation"],
                    flags=[link["status"] if link["status"] == "ambiguous" else "missing"],
                    candidates=[p for p in json.loads(link["candidates"]) if p in self.notes],
                )
            else:
                child = self.node(link["dst"], link["relation"], (*trail, path), depth + 1)
            support.children.append(child)
        return support

    def _readable(self, path: str) -> bool:
        row = self.notes.get(path)
        return row is not None and visibility(row["sensitivity"], self.access) is Visibility.FULL


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None
