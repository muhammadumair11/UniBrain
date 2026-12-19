"""Retry protection and record-specific evidence for information migration only."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brain.history.changelog import read_log
from brain.kernel.blocks.digest import sha256_json
from brain.kernel.notes.catalog import Catalog
from brain.kernel.types import Registry
from brain.write.queue import list_proposals


def _identity(kind: str, title: str) -> str:
    return sha256_json([kind, " ".join(title.casefold().split())])


@dataclass
class MigrationBatch:
    records: list[dict[str, Any]] = field(default_factory=list)
    receipts: list[dict[str, Any]] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)
    by_id: dict[str, dict[str, Any]] = field(default_factory=dict)

    def bind(self, ids: list[str]) -> None:
        self.by_id = dict(zip(ids, self.receipts, strict=True))

    def details(self, ids: list[str]) -> dict[str, Any]:
        return {"migration_records": {key: self.by_id[key] for key in ids}}


def _prior(root: Path, live: set[str]) -> tuple[set[str], set[str]]:
    """Use the same journal as undo. Removed record IDs no longer suppress imports."""
    applied = {
        receipt["digest"]
        for change in read_log(root)
        for key, receipt in change.details.get("migration_records", {}).items()
        if key in live
    }
    pending: set[str] = set()
    for proposal in list_proposals(root):
        for receipt in proposal.details.get("migration_records", {}).values():
            pending.update((receipt["digest"], receipt["identity"]))
    return applied, pending


def prepare(
    root: Path,
    catalog: Catalog,
    registry: Registry,
    records: Sequence[Mapping[str, Any] | str],
) -> MigrationBatch:
    """Never merge by title. Stop before planning a conflicting or pending batch."""
    notes = catalog.notes()
    applied, pending = _prior(root, {entry.id for entry in notes if entry.id})
    occupied = {_identity(e.type or "", e.title) for e in notes if e.title}
    occupied.update(
        _identity(e.type, "")
        for e in notes
        if e.type and e.type in registry.types and registry[e.type].singleton
    )
    batch = MigrationBatch()
    for index, raw in enumerate(records):
        if not isinstance(raw, Mapping):
            raise ValueError("Migration requires structured records.")
        item = dict(raw)
        kind = item["type"]
        title = "" if registry[kind].singleton else str(item.get("title") or "")
        identity = _identity(kind, title)
        digest = sha256_json(item, sort_keys=True)
        if digest in applied:
            batch.skipped.append({"index": index, "status": "unchanged", "type": kind})
            continue
        named = bool(title.strip()) or registry[kind].singleton
        if digest in pending or (named and identity in pending):
            raise ValueError(f"Record {index + 1} needs an existing review decision first.")
        if named and identity in occupied:
            raise ValueError(f"Resolve the identity of record {index + 1} before adding it.")
        applied.add(digest)
        occupied.add(identity)
        refs = item.get("evidence_refs", [])
        batch.receipts.append({"digest": digest, "identity": identity, "evidence_refs": refs})
        batch.records.append(item)
    return batch
