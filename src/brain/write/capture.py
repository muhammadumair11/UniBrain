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
from typing import Any

from brain.agency import grants, policy
from brain.history.changelog import Change, FileChange
from brain.kernel.io.lock import vault_lock
from brain.kernel.notes.catalog import Catalog, Entry
from brain.kernel.notes.links import body_links, property_links
from brain.kernel.notes.note import Note
from brain.kernel.types import MAX_CAPTURE_TEXT, Registry
from brain.kernel.validation import Issue, Severity
from brain.write import migration
from brain.write.create import create_note
from brain.write.gateway import PolicyRefusal, assess
from brain.write.migration_links import guard_links
from brain.write.queue import Proposal
from brain.write.unit import UnitOfWork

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


_Planned = tuple[dict[str, Any], FileChange]


def _input_problem(
    records: Sequence[Mapping[str, Any] | str],
    owner_text: str | None,
    excerpts: Sequence[str | None] | None,
) -> Issue | None:
    """Why the capture input can't be used, checked before anything is read or written."""
    if not records:
        return _error("empty", "Nothing to capture.", "Pass records.")
    if len(records) > MAX_RECORDS:
        return _error(
            "too-many",
            f"A capture holds at most {MAX_RECORDS} records.",
            "Split the material into several captures.",
        )
    if owner_text is None and excerpts is None:
        return None
    if (
        not owner_text
        or len(owner_text) > MAX_CAPTURE_TEXT
        or excerpts is None
        or len(excerpts) != len(records)
        or not any(excerpts)
    ):
        return _error(
            "capture-evidence",
            "Capture evidence needs owner text and one slot per record.",
            f"Send owner_text up to {MAX_CAPTURE_TEXT} characters and at least one"
            " excerpt. Use null for records without an excerpt.",
        )
    for index, excerpt in enumerate(excerpts):
        if excerpt is not None and (not excerpt.strip() or excerpt not in owner_text):
            return _error(
                "capture-evidence",
                "The excerpt does not match the supplied owner text.",
                "Copy the passage exactly, or use null.",
                f"excerpts[{index}]",
            )
    return None


def _plan(
    unit: UnitOfWork,
    registry: Registry,
    records: Sequence[Mapping[str, Any] | str],
    *,
    source: str,
    moment: dt.datetime,
    catalog: Catalog,
    excerpts: Sequence[str | None] | None,
) -> tuple[Catalog, list[_Planned], list[Issue]]:
    """Dry-run every record against a catalog that grows with the batch."""
    planned: list[_Planned] = []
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
            unit,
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
        note = Note.parse(dry.text)
        fields = note.fields()
        if unit.context.information_only and fields.get("sensitivity") in (
            "secret",
            "confidential",
        ):
            failures.append(
                _error(
                    "information-only",
                    f"Record {index + 1} needs protected handling.",
                    "Defer it. Do not remove its protection or retry with lower sensitivity.",
                )
            )
            continue
        title = fields.get("title")
        kind = fields.get("type")
        warnings = [str(issue) for issue in dry.issues]
        if (unit.context.information_only or kind == "source") and not any(
            line.strip() and not line.startswith("## ") for line in note.body.splitlines()
        ):
            warnings.append(
                "Properties only. Check the evidence for missing context before reporting "
                "completion. Fill empty template sections if supported, otherwise report "
                "the gap. Do not recapture this record."
            )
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
                    "warnings": warnings,
                },
                FileChange(dry.path, None, dry.text),
            )
        )
    return catalog, planned, failures


def _route(
    unit: UnitOfWork,
    registry: Registry,
    planned: list[_Planned],
    *,
    source: str,
    draft: bool,
) -> tuple[list[_Planned], list[_Planned]] | Issue:
    """Split the planned records into those applied now and those that wait for review."""
    if unit.context.information_only:
        try:
            guard_links(unit.index, registry, [change for _, change in planned])
        except policy.PolicyError as exc:
            return _error("restricted", str(exc), "Resolve the target before migrating.")
    apply_now: list[_Planned] = []
    wait: list[_Planned] = []
    for info, change in planned:
        typedef = registry[str(info["type"])]
        decision_details: dict[str, Any] = {"role": unit.context.role}
        try:
            review, level, _ = assess(
                unit.index,
                op="capture",
                by=source,
                files=[change],
                details=decision_details,
                typedef=typedef,
                registry=registry,
            )
        except policy.PolicyError as exc:
            return _error("restricted", f"{info['title']}: {exc}", "Leave it out.")
        decision_details["delegation_level"] = level
        context = unit.context
        if draft or context.draft or context.paused:
            review = True
        elif review and grants.match(
            unit.root, "capture", source, [change], decision_details, context
        ):
            review = False
        (wait if review else apply_now).append((info, change))
    return apply_now, wait


def capture(  # noqa: PLR0913
    unit: UnitOfWork,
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
    root = unit.root
    problem = _input_problem(records, owner_text, excerpts)
    if problem is not None:
        return CaptureResult(False, issues=[problem])
    moment = (now or dt.datetime.now()).replace(microsecond=0)
    with vault_lock(root, by=source):
        catalog = unit.index.catalog(registry)
        batch = None
        if unit.context.information_only:
            try:
                batch = migration.prepare(root, catalog, registry, records)
            except ValueError as exc:
                return CaptureResult(
                    False,
                    issues=[
                        _error(
                            "migration-conflict",
                            str(exc),
                            "Check history and pending reviews. Reuse confirmed matches by ID.",
                        )
                    ],
                )
            records = batch.records
            if not records:
                return CaptureResult(True, records=batch.skipped)
        catalog, planned, failures = _plan(
            unit,
            registry,
            records,
            source=source,
            moment=moment,
            catalog=catalog,
            excerpts=excerpts,
        )
        if failures:
            return CaptureResult(False, issues=failures)
        if batch is not None:
            batch.bind([info["id"] for info, _ in planned])
        routed = _route(unit, registry, planned, source=source, draft=draft)
        if isinstance(routed, Issue):
            return CaptureResult(False, issues=[routed])
        apply_now, wait = routed
        if wait and apply_now:
            pending = _review_paths(
                catalog, [change for _, change in planned], {change.path for _, change in wait}
            )
            wait = [item for item in planned if item[1].path in pending]
            apply_now = [item for item in planned if item[1].path not in pending]
        return _submit(unit, registry, (apply_now, wait), source, origin, moment, batch)


def _submit(
    unit: UnitOfWork,
    registry: Registry,
    groups: tuple[list[_Planned], list[_Planned]],
    source: str,
    origin: str | None,
    moment: dt.datetime,
    batch: migration.MigrationBatch | None,
) -> CaptureResult:
    """Keep evidence with the exact applied or proposed subset of the batch."""
    apply_now, wait = groups
    capture_id = "cap_" + uuid.uuid4().hex[:20]
    details = {"capture": capture_id, "origin": origin}
    result = CaptureResult(True, capture_id, records=batch.skipped if batch else [])
    try:
        for group, force in ((apply_now, False), (wait, True)):
            if not group:
                continue
            typedef = registry[str(group[0][0]["type"])]
            evidence = batch.details([info["id"] for info, _ in group]) if batch else {}
            submission = unit.submit(
                typedef,
                registry=registry,
                op="capture",
                by=source,
                files=[change for _, change in group],
                note_id=None,
                details=details | evidence | {"records": [info["title"] for info, _ in group]},
                summary=f"capture of {len(group)} records" + (f" from {origin}" if origin else ""),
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
