"""Capture: many records from one source, written and undone together .

A conversation, a book chapter or a journal entry usually becomes several records at once: the
source itself, the ideas in it, people, intents and actions. `capture` writes them as one
change set:

1. Every record is checked and placed first (a dry run), against a catalog that grows with the
   batch, so later records can link to earlier ones by title and names never collide.
   If any record is invalid or refused, nothing is written.
2. Eligible records are written as **one** logged change.
3. Records that must wait for the owner (for example an AI's portrait) become **one** proposal.
   Only records connected to a pending record by links within the batch wait with it.
4. Exact excerpts are checked against the supplied owner text and travel with their record.

Records are written in the order given; list the records others link to first.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brain.agency import grants, permissions, policy
from brain.core.catalog import Catalog, Entry
from brain.core.links import body_links, property_links
from brain.core.lock import vault_lock
from brain.core.note import Note
from brain.core.types import MAX_CAPTURE_TEXT, Registry
from brain.core.validate import Issue, Severity
from brain.history.changelog import Change, FileChange
from brain.index.store import fast_catalog
from brain.write.create import create_note
from brain.write.gateway import PolicyRefusal, assess, submit
from brain.write.queue import Proposal

MAX_RECORDS = 50


@dataclass
class CaptureResult:
    ok: bool
    capture_id: str | None = None
    records: list[dict[str, Any]] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    change: Change | None = None
    proposal: Proposal | None = None


def _error(code: str, message: str, fix: str, where: str | None = None) -> Issue:
    return Issue(Severity.ERROR, code, where, message, fix)


def _review_paths(catalog: Catalog, files: Sequence[FileChange], pending: set[str]) -> set[str]:
    """Keep linked records together, including indirect links."""
    neighbors: dict[str, set[str]] = {change.path: set() for change in files}
    for change in files:
        note = Note.parse(change.after or "")
        for link in property_links(note.fields()) + body_links(note.body):
            target = catalog.resolve(link, change.path).path
            if target is not None and target in neighbors:
                neighbors[change.path].add(target)
                neighbors[target].add(change.path)
    remaining = list(pending)
    while remaining:
        attached = neighbors[remaining.pop()] - pending
        pending.update(attached)
        remaining.extend(attached)
    return pending


def capture(
    root: Path,
    registry: Registry,
    records: Sequence[Mapping[str, Any] | str],
    *,
    source: str,
    origin: str | None = None,
    owner_text: str | None = None,
    excerpts: Sequence[str | None] | None = None,
    draft: bool = False,
    now: dt.datetime | None = None,
) -> CaptureResult:
    """Capture records and optional exact excerpts from direct owner input."""
    if not records:
        return CaptureResult(
            False, issues=[_error("empty", "Nothing to capture.", "Pass records.")]
        )
    if len(records) > MAX_RECORDS:
        return CaptureResult(
            False,
            issues=[
                _error(
                    "too-many",
                    f"A capture holds at most {MAX_RECORDS} records.",
                    "Split the material into several captures.",
                )
            ],
        )
    if owner_text is not None or excerpts is not None:
        if (
            not owner_text
            or len(owner_text) > MAX_CAPTURE_TEXT
            or excerpts is None
            or len(excerpts) != len(records)
            or not any(excerpts)
        ):
            return CaptureResult(
                False,
                issues=[
                    _error(
                        "capture-evidence",
                        "Capture evidence needs owner text and one slot per record.",
                        f"Send owner_text up to {MAX_CAPTURE_TEXT} characters and at least one"
                        " excerpt. Use null for records without an excerpt.",
                    )
                ],
            )
        for index, excerpt in enumerate(excerpts):
            if excerpt is not None and (not excerpt.strip() or excerpt not in owner_text):
                return CaptureResult(
                    False,
                    issues=[
                        _error(
                            "capture-evidence",
                            "The excerpt does not match the supplied owner text.",
                            "Copy the passage exactly, or use null.",
                            f"excerpts[{index}]",
                        )
                    ],
                )
    moment = (now or dt.datetime.now()).replace(microsecond=0)
    capture_id = "cap_" + uuid.uuid4().hex[:20]
    with vault_lock(root, by=source):
        catalog = fast_catalog(root, registry)
        planned: list[tuple[dict[str, Any], FileChange]] = []
        failures: list[Issue] = []
        for index, content in enumerate(records):
            if isinstance(content, Mapping) and content.get("encrypted"):
                failures.append(
                    _error(
                        "encrypted",
                        f"record {index + 1}: encrypted notes are written one at a time",
                        "Create the encrypted note with an unlocked write.",
                        f"records[{index}]",
                    )
                )
                continue
            dry = create_note(
                root,
                registry,
                content,
                source=source,
                now=moment,
                dry_run=True,
                catalog=catalog,
                capture_excerpt=excerpts[index] if excerpts is not None else None,
            )
            if not dry.ok or dry.path is None or dry.text is None:
                failures += [
                    _error(
                        issue.code,
                        f"record {index + 1}: {issue.message}",
                        issue.fix,
                        f"records[{index}].{issue.field}" if issue.field else f"records[{index}]",
                    )
                    for issue in dry.issues
                    if issue.severity is Severity.ERROR
                ]
                continue
            fields = Note.parse(dry.text).fields()
            title = fields.get("title")
            kind = fields.get("type")
            entry = Entry(dry.path, True, dry.id, str(title or ""), str(kind) if kind else None)
            catalog = Catalog([*catalog.entries.values(), entry], catalog.problems)
            planned.append(
                (
                    {
                        "title": title,
                        "type": kind,
                        "path": dry.path,
                        "id": dry.id,
                        "has_excerpt": excerpts is not None and excerpts[index] is not None,
                        "warnings": [str(issue) for issue in dry.issues],
                    },
                    FileChange(dry.path, None, dry.text),
                )
            )
        if failures:
            return CaptureResult(False, issues=failures)
        apply_now: list[tuple[dict[str, Any], FileChange]] = []
        wait: list[tuple[dict[str, Any], FileChange]] = []
        for info, change in planned:
            typedef = registry[str(info["type"])]
            decision_details: dict[str, Any] = {"role": policy.ROLE.get()}
            try:
                review, level, _ = assess(
                    root,
                    op="capture",
                    by=source,
                    files=[change],
                    details=decision_details,
                    typedef=typedef,
                    registry=registry,
                )
            except policy.PolicyError as exc:
                return CaptureResult(
                    False,
                    issues=[_error("restricted", f"{info['title']}: {exc}", "Leave it out.")],
                )
            decision_details["delegation_level"] = level
            runtime = permissions.RUNTIME.get() or {}
            if draft or runtime.get("draft") or runtime.get("paused"):
                review = True
            elif review and grants.match(root, "capture", source, [change], decision_details):
                review = False
            (wait if review else apply_now).append((info, change))
        if wait and apply_now:
            pending = _review_paths(
                catalog, [change for _, change in planned], {change.path for _, change in wait}
            )
            wait = [item for item in planned if item[1].path in pending]
            apply_now = [item for item in planned if item[1].path not in pending]
        details = {"capture": capture_id, "origin": origin}
        result = CaptureResult(True, capture_id)
        try:
            for group, force in ((apply_now, False), (wait, True)):
                if not group:
                    continue
                typedef = registry[str(group[0][0]["type"])]
                submission = submit(
                    root,
                    typedef,
                    registry=registry,
                    op="capture",
                    by=source,
                    files=[change for _, change in group],
                    note_id=None,
                    details=details | {"records": [info["title"] for info, _ in group]},
                    summary=f"capture of {len(group)} records"
                    + (f" from {origin}" if origin else ""),
                    now=moment,
                    force_review=force,
                )
                status = "proposed" if submission.proposal is not None else "applied"
                for info, _ in group:
                    result.records.append({**info, "status": status})
                result.change = result.change or submission.change
                result.proposal = result.proposal or submission.proposal
        except PolicyRefusal as exc:
            return CaptureResult(False, issues=[_error("restricted", str(exc), "Leave it out.")])
    return result
