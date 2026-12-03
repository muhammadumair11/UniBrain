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

from brain.core import fileio
from brain.core.catalog import Catalog, ResolutionStatus
from brain.core.links import body_links, property_links
from brain.core.note import Note
from brain.core.record import follows_sections
from brain.core.types import Registry
from brain.core.validate import Issue, Severity, validate
from brain.history.observe import pending_count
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


def check(root: Path, registry: Registry) -> CheckReport:
    catalog = Catalog.scan(root)
    report = CheckReport()

    for problem in catalog.problems:
        fix = {
            "duplicate-id": (
                "give all but one of them a new ID "
                "('unibrain check --fix ids' after removing the copies)"
            ),
            "invalid-id": "remove the id line; 'unibrain check --fix ids' will add a valid one",
            "unreadable-frontmatter": (
                "fix the properties in Obsidian (often a value with ': ' needs quotes)"
            ),
            "not-utf8": "save the file as UTF-8 text",
        }.get(problem.kind, "fix the file")
        for path in problem.paths:
            report.findings.append(
                Finding(path, _issue(Severity.ERROR, problem.kind, None, problem.message, fix))
            )

    singletons: Counter[str] = Counter()
    for entry in catalog.notes():
        report.notes_checked += 1
        text = fileio.read_text(root, entry.path)
        if text is None:
            continue
        note = Note.parse(text)
        if is_encrypted(note) and valid_frame(note):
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
        type_name = fields.get("type")
        if type_name is None:
            report.findings.append(
                Finding(
                    entry.path,
                    _issue(
                        Severity.WARNING,
                        "no-type",
                        "type",
                        "this note has no type",
                        f"add 'type:' with one of {', '.join(registry.names())}, "
                        "or leave it as a plain note",
                    ),
                )
            )
        else:
            for issue in validate(fields, registry):
                report.findings.append(Finding(entry.path, issue))
            if isinstance(type_name, str) and type_name in registry:
                typedef = registry[type_name]
                if typedef.strict_sections and not follows_sections(note.body, typedef):
                    report.findings.append(
                        Finding(
                            entry.path,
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
                if not (entry.path + "/").startswith(prefix):
                    report.findings.append(
                        Finding(
                            entry.path,
                            _issue(
                                Severity.WARNING,
                                "wrong-folder",
                                None,
                                f"{type_name} notes belong in '{prefix.rstrip('/')}'",
                                f"move it to '{prefix}{posixpath.basename(entry.path)}'",
                            ),
                        )
                    )
                if typedef.singleton:
                    singletons[type_name] += 1

        links = body_links(note.body) + property_links(fields)
        for link in links:
            if link.is_self_link:
                continue
            result = catalog.resolve(link, entry.path)
            if result.status is ResolutionStatus.MISSING:
                report.findings.append(
                    Finding(
                        entry.path,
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
                report.findings.append(
                    Finding(
                        entry.path,
                        _issue(
                            Severity.WARNING,
                            "ambiguous-link",
                            link.field,
                            f"[[{link.target}]] could mean: {', '.join(result.candidates)}",
                            "link with the folder path, e.g. [[Folder/Name]]",
                        ),
                    )
                )

    for type_name, count in singletons.items():
        if count > 1:
            report.findings.append(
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

    report.pending_proposals = len(list_proposals(root))
    report.unobserved_edits = pending_count(root)
    return report
