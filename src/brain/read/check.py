"""`check`: a health report for the whole vault.

`check` **only reports**. It never writes anything, not even inside ``_brain/``; every finding
says what is wrong and how to fix it. What it looks at:

* **files**: unreadable properties, non-UTF-8 files, duplicate or invalid IDs;
* **types**: each typed note against its type (the same validation as writes), notes with no
  type, notes outside their type's folder, more than one note of a singleton type;
* **links**: links to notes that don't exist, links that could mean several notes;
* **secrets**: things in plain notes that look like passwords, API keys or tokens;
* **queue and edits**: proposals waiting for review, and notes changed since the engine last
  observed them.
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brain.history.observe import pending_count
from brain.kernel.io import fileio
from brain.kernel.notes.catalog import Catalog, ResolutionStatus
from brain.kernel.notes.links import body_links, property_links
from brain.kernel.notes.note import Note
from brain.kernel.notes.record import follows_sections
from brain.kernel.notes.version import upgrade_note
from brain.kernel.types import Registry, TypeDef
from brain.kernel.validation import Issue, Severity, validate
from brain.secrets.notes import is_encrypted, valid_frame
from brain.write.queue import list_proposals

_SECRET_PATTERNS: list[tuple[str, re.Pattern[str], Severity]] = [
    (
        "private key",
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY"),
        Severity.ERROR,
    ),
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), Severity.ERROR),
    (
        "GitHub token",
        re.compile(r"\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{36,}\b"),
        Severity.ERROR,
    ),
    ("GitLab personal access token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}"), Severity.ERROR),
    ("Google API key", re.compile(r"\bAIza[A-Za-z0-9_-]{35}\b"), Severity.ERROR),
    (
        "Stripe secret key",
        re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{20,}\b"),
        Severity.ERROR,
    ),
    ("API key", re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}"), Severity.ERROR),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), Severity.ERROR),
    (
        "password-like value",
        re.compile(
            r"(?im)^\s*[-*]?\s*"
            r"(?:password|passwd|pwd|passcode|pin|api[_ -]?key|secret|token)\s*[:=]\s*\S+"
        ),
        Severity.WARNING,
    ),
]


@dataclass(frozen=True)
class Finding:
    path: str | None
    issue: Issue


@dataclass
class CheckReport:
    findings: list[Finding] = field(default_factory=list)
    versions: Counter[str] = field(default_factory=Counter)
    notes_checked: int = 0
    pending_proposals: int = 0
    unobserved_edits: int = 0

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.issue.severity is Severity.ERROR]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.issue.severity is Severity.WARNING]

    def codes(self, path: str | None = None) -> set[str]:
        return {f.issue.code for f in self.findings if path is None or f.path == path}

    @property
    def clean(self) -> bool:
        return not self.errors


def _issue(severity: Severity, code: str, field_name: str | None, message: str, fix: str) -> Issue:
    return Issue(severity, code, field_name, message, fix)


def _folder_prefix(folder: str) -> str:
    """The fixed part of a type's folder pattern ('04 Projects/{title}' -> '04 Projects/')."""
    fixed = folder.split("{", 1)[0]
    return (
        fixed
        if fixed.endswith("/")
        else (fixed.rsplit("/", 1)[0] + "/" if "{" in folder else fixed + "/")
    )


def _secret_findings(path: str, text: str) -> list[Finding]:
    found = []
    for name, pattern, severity in _SECRET_PATTERNS:
        if pattern.search(text):
            fix = (
                "move it into the secret store ('unibrain secret add') and delete it from the note"
                if severity is Severity.ERROR
                else "if this is a real password, move it into the secret store; otherwise ignore"
            )
            found.append(
                Finding(
                    path,
                    _issue(
                        severity, "plain-secret", None, f"this note seems to contain a {name}", fix
                    ),
                )
            )
    return found


_CATALOG_FIXES = {
    "duplicate-id": (
        "give all but one of them a new ID ('unibrain check --fix ids' after removing the copies)"
    ),
    "invalid-id": "remove the id line; 'unibrain check --fix ids' will add a valid one",
    "unreadable-frontmatter": (
        "fix the properties in Obsidian (often a value with ': ' needs quotes)"
    ),
    "not-utf8": "save the file as UTF-8 text",
}


def _catalog_findings(catalog: Catalog) -> list[Finding]:
    found = []
    for problem in catalog.problems:
        fix = _CATALOG_FIXES.get(problem.kind, "fix the file")
        for path in problem.paths:
            found.append(
                Finding(path, _issue(Severity.ERROR, problem.kind, None, problem.message, fix))
            )
    return found


def _typedef_findings(
    path: str, note: Note, typedef: TypeDef, type_name: str, singletons: Counter[str]
) -> list[Finding]:
    found = []
    if typedef.strict_sections and not follows_sections(note.body, typedef):
        found.append(
            Finding(
                path,
                _issue(
                    Severity.ERROR,
                    "section-layout",
                    "sections",
                    "The note does not follow its declared section layout.",
                    f"Use the headings from 'unibrain template {type_name}'.",
                ),
            )
        )
    prefix = _folder_prefix(typedef.folder)
    if not (path + "/").startswith(prefix):
        found.append(
            Finding(
                path,
                _issue(
                    Severity.WARNING,
                    "wrong-folder",
                    None,
                    f"{type_name} notes belong in '{prefix.rstrip('/')}'",
                    f"move it to '{prefix}{posixpath.basename(path)}'",
                ),
            )
        )
    if typedef.singleton:
        singletons[type_name] += 1
    return found


def _type_findings(
    path: str,
    note: Note,
    fields: dict[str, Any],
    registry: Registry,
    singletons: Counter[str],
) -> list[Finding]:
    type_name = fields.get("type")
    if type_name is None:
        return [
            Finding(
                path,
                _issue(
                    Severity.WARNING,
                    "no-type",
                    "type",
                    "this note has no type",
                    f"add 'type:' with one of {', '.join(registry.names())}, "
                    "or leave it as a plain note",
                ),
            )
        ]
    found = [Finding(path, issue) for issue in validate(fields, registry)]
    if isinstance(type_name, str) and type_name in registry:
        found += _typedef_findings(path, note, registry[type_name], type_name, singletons)
    return found


def _link_findings(
    catalog: Catalog, path: str, note: Note, fields: dict[str, Any]
) -> list[Finding]:
    found = []
    links = body_links(note.body) + property_links(fields)
    for link in links:
        if link.is_self_link:
            continue
        result = catalog.resolve(link, path)
        if result.status is ResolutionStatus.MISSING:
            found.append(
                Finding(
                    path,
                    _issue(
                        Severity.WARNING,
                        "missing-link",
                        link.field,
                        f"[[{link.target}]] doesn't exist",
                        "create the note or fix the link",
                    ),
                )
            )
        elif result.status is ResolutionStatus.AMBIGUOUS:
            found.append(
                Finding(
                    path,
                    _issue(
                        Severity.WARNING,
                        "ambiguous-link",
                        link.field,
                        f"[[{link.target}]] could mean: {', '.join(result.candidates)}",
                        "link with the folder path, e.g. [[Folder/Name]]",
                    ),
                )
            )
    return found


def _singleton_findings(singletons: Counter[str]) -> list[Finding]:
    found = []
    for type_name, count in singletons.items():
        if count > 1:
            found.append(
                Finding(
                    None,
                    _issue(
                        Severity.ERROR,
                        "singleton-duplicate",
                        "type",
                        f"there are {count} {type_name} notes; there should be one",
                        "merge them into one note and archive the others",
                    ),
                )
            )
    return found


def check(root: Path, registry: Registry, *, index_fresh: bool) -> CheckReport:
    """Check the vault; ``index_fresh`` says whether this command already refreshed the index."""
    catalog = Catalog.scan(root)
    report = CheckReport()
    report.findings += _catalog_findings(catalog)

    singletons: Counter[str] = Counter()
    for entry in catalog.notes():
        report.notes_checked += 1
        text = fileio.read_text(root, entry.path)
        if text is None:
            continue
        note = Note.parse(text)
        if is_encrypted(note) and valid_frame(note):
            report.versions["encrypted"] += 1
            report.findings += _secret_findings(entry.path, text.removesuffix(note.body))
            continue
        report.findings += _secret_findings(entry.path, text)
        if is_encrypted(note):
            report.findings.append(
                Finding(
                    entry.path,
                    _issue(
                        Severity.ERROR,
                        "invalid-encrypted-note",
                        "encrypted",
                        "Encrypted note frame is invalid.",
                        "Restore the encrypted file from backup or create a new encrypted note.",
                    ),
                )
            )
            continue
        if note.frontmatter_error is not None:
            continue  # already reported as a catalog problem
        fields = note.fields()
        name = fields.get("type")
        if isinstance(name, str) and name in registry:
            try:
                _, changes = upgrade_note(note, registry[name])
                report.versions["upgradeable" if changes else "current"] += 1
            except ValueError as exc:
                report.versions["blocked"] += 1
                report.findings.append(
                    Finding(
                        entry.path,
                        _issue(
                            Severity.WARNING,
                            "migration-blocked",
                            "type_version",
                            str(exc),
                            "Review the original note and type definition.",
                        ),
                    )
                )
        report.findings += _type_findings(entry.path, note, fields, registry, singletons)
        report.findings += _link_findings(catalog, entry.path, note, fields)

    report.findings += _singleton_findings(singletons)
    report.pending_proposals = len(list_proposals(root))
    report.unobserved_edits = pending_count(root, index_fresh=index_fresh)
    return report
