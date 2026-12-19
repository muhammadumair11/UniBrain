"""`read`: one note at a chosen depth.

Depths, from smallest to largest, so an AI can ask for only what it needs:

* ``meta``: the note's properties, plus its links out and back (from the index);
* ``outline``: meta plus the headings, each with its level and word count;
* ``section``: meta plus the text under one heading;
* ``full``: meta plus the whole text.

The note is read from the file, so the answer is current even if the index is a moment behind;
links come from the index, refreshed first. Sensitivity decides what is returned (see
``read.visibility``): a confidential note in a locked session gives only its ID, type and title;
a secret note gives its properties, never its text. Problems are returned as issues with a fix,
like every other engine answer, never as exceptions.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brain.index.store import Index, catalog_from_index
from brain.kernel.access.purpose import denied
from brain.kernel.access.visibility import (
    LOCKED,
    TITLE_ONLY_FIELDS,
    Access,
    Visibility,
    visibility,
    withheld_reason,
)
from brain.kernel.blocks.digest import sha256_text
from brain.kernel.io import fileio
from brain.kernel.notes.body import headings, section_text
from brain.kernel.notes.note import Note
from brain.kernel.types import Registry
from brain.kernel.validation import Issue, Severity
from brain.secrets.notes import decrypt_note
from brain.secrets.store import SecretStoreError
from brain.write.edit import locate

DEPTHS = ("meta", "outline", "section", "full")


@dataclass(frozen=True)
class LinkInfo:
    relation: str
    field: str | None
    target: str
    path: str | None
    status: str
    title: str | None = None


@dataclass
class ReadResult:
    ok: bool
    path: str | None = None
    id: str | None = None
    title: str | None = None
    type: str | None = None
    sensitivity: str | None = None
    depth: str = "meta"
    properties: dict[str, Any] = field(default_factory=dict)
    links_out: list[LinkInfo] = field(default_factory=list)
    links_in: list[LinkInfo] = field(default_factory=list)
    outline: list[dict[str, Any]] = field(default_factory=list)
    text: str | None = None
    withheld: str | None = None
    issues: list[Issue] = field(default_factory=list)


def _issue(code: str, message: str, fix: str) -> Issue:
    return Issue(Severity.ERROR, code, None, message, fix)


def _fail(code: str, message: str, fix: str) -> ReadResult:
    return ReadResult(ok=False, issues=[_issue(code, message, fix)])


def read_note(
    index: Index,
    registry: Registry,
    ref: str,
    *,
    depth: str = "meta",
    section: str | None = None,
    access: Access = LOCKED,
    purpose: str | None = None,
) -> ReadResult:
    root = index.root
    if depth not in DEPTHS:
        return _fail("bad-depth", f"depth must be one of {', '.join(DEPTHS)}", "use depth meta")
    if depth == "section" and not section:
        return _fail("no-section", "depth 'section' needs a heading", "pass the section name")

    with index.connect(registry) as db:
        catalog = catalog_from_index(db)
        path, problem = locate(catalog, ref)
        if path is None:
            assert problem is not None
            return ReadResult(ok=False, issues=[problem])
        row = db.execute(
            "SELECT n.*, f.sha256 FROM notes n JOIN files f ON n.path = f.path WHERE n.path = ?",
            (path,),
        ).fetchone()
        out_rows = db.execute(
            "SELECT l.relation, l.field, l.target, l.dst, l.status, n.title, n.frontmatter"
            " FROM links l LEFT JOIN notes n ON l.dst = n.path WHERE l.src = ? ORDER BY l.seq",
            (path,),
        ).fetchall()
        in_rows = db.execute(
            "SELECT l.relation, l.field, l.target, l.src, l.status,"
            " n.sensitivity, n.frontmatter, n.title"
            " FROM links l JOIN notes n ON l.src = n.path WHERE l.dst = ? AND l.src != ?"
            " ORDER BY l.src, l.seq",
            (path, path),
        ).fetchall()
    if row is None:  # pragma: no cover - the index was refreshed just before
        return _fail("not-indexed", f"{path} is not in the index", "run 'unibrain index rebuild'")
    properties = json.loads(row["frontmatter"])
    if denied(properties.get("use_limits"), purpose):
        return _fail(
            "use-limit",
            "The note is unavailable for this purpose.",
            "Provide an allowed purpose or ask the vault owner about the use limits.",
        )

    level = visibility(row["sensitivity"], access)
    encrypted = properties.get("encrypted") is True
    if encrypted and access.note_key is None:
        level = Visibility.TITLE
    result = ReadResult(
        ok=True,
        path=path,
        id=row["id"],
        title=row["title"],
        type=row["type"],
        sensitivity=row["sensitivity"],
        depth=depth,
        withheld=withheld_reason(level),
    )
    if level is Visibility.TITLE:
        result.properties = {k: properties[k] for k in TITLE_ONLY_FIELDS if k in properties}
        return result
    result.properties = properties
    result.links_out = [
        LinkInfo(r["relation"], r["field"], r["target"], r["dst"], r["status"], r["title"])
        for r in out_rows
        if r["frontmatter"] is None
        or not denied(json.loads(r["frontmatter"]).get("use_limits"), purpose)
    ]
    result.links_in = [
        LinkInfo(r["relation"], r["field"], r["target"], r["src"], r["status"], r["title"])
        for r in in_rows
        if visibility(r["sensitivity"], access) is Visibility.FULL
        and not denied(json.loads(r["frontmatter"]).get("use_limits"), purpose)
    ]
    if row["problem"]:
        result.issues.append(
            Issue(
                Severity.WARNING,
                "unreadable-frontmatter",
                None,
                row["problem"],
                "fix the note's properties in Obsidian",
            )
        )
    if level is Visibility.META or (depth == "meta" and not encrypted):
        return result
    return _with_text(root, result, row["sha256"], encrypted, access, section)


def _with_text(
    root: Path,
    result: ReadResult,
    sha256: str,
    encrypted: bool,
    access: Access,
    section: str | None,
) -> ReadResult:
    """Add the note's decrypted properties and the body the depth asks for."""
    path = result.path
    assert path is not None
    text = fileio.read_text(root, path)
    if text is None:  # pragma: no cover - removed between the index and the read
        return _fail("not-found", f"{path} disappeared", "try again")
    if sha256_text(text) != sha256:
        return _fail("note-changed", "The note changed while it was being read.", "Retry the read.")
    note = Note.parse(text)
    if encrypted:
        assert access.note_key is not None
        try:
            note = decrypt_note(note, access.note_key)
        except SecretStoreError as exc:
            return _fail(
                "encrypted-note",
                str(exc),
                "Check the vault key or restore the encrypted file from backup.",
            )
        result.properties = note.fields()
        if result.depth == "meta":
            return result
    return with_body(result, note.body, section)


def with_body(result: ReadResult, body: str, section: str | None) -> ReadResult:
    if result.depth == "outline":
        result.outline = _outline(body)
    elif result.depth == "section":
        assert section is not None
        found = section_text(body, section)
        if found is None:
            names = ", ".join(h.text for h in headings(body)) or "none"
            result.ok = False
            result.issues.append(
                _issue(
                    "no-such-section",
                    f"{result.path} has no heading '{section}'",
                    f"use one of: {names}",
                )
            )
        result.text = found
    elif result.depth == "full":
        result.text = body
    return result


def _outline(body: str) -> list[dict[str, Any]]:
    found = headings(body)
    lines = body.splitlines()
    outline = []
    for index, heading in enumerate(found):
        end = found[index + 1].line if index + 1 < len(found) else len(lines)
        words = sum(len(line.split()) for line in lines[heading.line + 1 : end])
        outline.append({"level": heading.level, "heading": heading.text, "words": words})
    return outline
