"""Check facts imported for onboarding: each answers an open item and quotes its evidence.

Shared by the CV step and the other import sources. The client reads the document and proposes
records; the engine checks each against the source's rules, adds its evidence to the body and
dry-runs it through the write path, so nothing is written until the whole import is submitted.
"""

from dataclasses import dataclass
from typing import Any

from brain.history.changelog import FileChange
from brain.kernel.notes.catalog import Catalog, Entry
from brain.kernel.notes.record import from_input
from brain.kernel.types import Registry
from brain.onboarding.recipe import matches
from brain.write import create
from brain.write.gateway import assess
from brain.write.unit import UnitOfWork


@dataclass(frozen=True)
class Rules:
    """What one kind of source may answer, and how its messages and evidence read."""

    label: str
    types: frozenset[str]
    profile_fields: frozenset[str]
    profile_message: str
    note_tags: frozenset[str]
    note_message: str
    scope_message: str
    error: type[Exception] = ValueError
    """What a refusal raises; the CV step keeps plain ``ValueError`` as before."""


@dataclass(frozen=True)
class Fact:
    content: dict[str, Any]
    excerpt: str | None = None
    """None for the import's own source record, which needs no evidence."""
    source: str | None = None
    """The note the evidence links to."""


def _check(rules: Rules, content: dict[str, Any], open_items: list[dict[str, Any]]) -> None:
    record = from_input(content)
    if record.type_name not in rules.types or not any(
        record.type_name == item["template"]
        and matches(record.fields, item["rule"], item["expected"])
        for item in open_items
    ):
        raise rules.error(rules.scope_message)
    if record.type_name == "profile" and record.fields.keys() - {
        "type",
        "title",
        "tags",
        "sensitivity",
        *rules.profile_fields,
    }:
        raise rules.error(rules.profile_message)
    if record.type_name == "note" and not set(record.fields.get("tags", [])) <= rules.note_tags:
        raise rules.error(rules.note_message)


def prepare(
    unit: UnitOfWork,
    registry: Registry,
    *,
    by: str,
    rules: Rules,
    facts: list[Fact],
    open_items: list[dict[str, Any]],
) -> tuple[list[FileChange], dict[str, str]]:
    """New files for every fact, and the evidence quoted for each record path."""
    catalog = Catalog.scan(unit.root)
    files: list[FileChange] = []
    evidence: dict[str, str] = {}
    for fact in facts:
        content = fact.content
        if fact.excerpt is not None:
            _check(rules, content, open_items)
            content = dict(content)
            content["body"] = (
                str(content.get("body", ""))
                + f"\n\n{rules.label} source: [[{fact.source}]]\n\n{rules.label} evidence: "
                + fact.excerpt
            )
        dry = create.create_note(unit, registry, content, source=by, dry_run=True, catalog=catalog)
        if not dry.ok or not dry.path or not dry.text:
            raise rules.error(
                f"Invalid {rules.label} record: " + "; ".join(issue.message for issue in dry.issues)
            )
        item = FileChange(dry.path, None, dry.text)
        assess(unit.index, op="capture", by=by, files=[item], details={}, registry=registry)
        files.append(item)
        catalog = Catalog(
            [
                *catalog.entries.values(),
                Entry(dry.path, True, dry.id, str(content["title"]), str(content["type"])),
            ],
            catalog.problems,
        )
        if fact.excerpt is not None:
            evidence[dry.path] = fact.excerpt
    return files, evidence
