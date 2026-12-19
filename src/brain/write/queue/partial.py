"""Split a proposal into independent groups of files that can be decided one at a time.

Approving selected groups lives in ``brain.orchestration.approval.groups``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from brain.kernel.notes.note import Note
from brain.write.queue.models import Proposal


def groups(root: Path, proposal: Proposal) -> list[dict[str, Any]]:
    """Connected files are indivisible; internal state/configuration batches never split."""
    from brain.agency.permissions import digest
    from brain.kernel.notes.catalog import Catalog, Entry
    from brain.kernel.notes.links import body_links, property_links

    if any(not f.path.endswith(".md") or f.path.startswith(("_", ".")) for f in proposal.files):
        return [{"id": digest(proposal.files), "paths": [f.path for f in proposal.files]}]
    existing = Catalog.scan(root)
    entries = dict(existing.entries)
    for item in proposal.files:
        fields = Note.parse(item.after or item.before or "").fields()
        entries[item.path] = Entry(
            item.path, True, fields.get("id"), str(fields.get("title", "")), fields.get("type")
        )
    catalog = Catalog(list(entries.values()), existing.problems)
    neighbors: dict[str, set[str]] = {f.path: set() for f in proposal.files}
    for item in proposal.files:
        for text in (item.before, item.after):
            note = Note.parse(text or "")
            for link in property_links(note.fields()) + body_links(note.body):
                for view in (existing, catalog):
                    resolution = view.resolve(link, item.path)
                    targets = {resolution.path, *resolution.candidates}
                    for target in targets & neighbors.keys():
                        if target:
                            neighbors[item.path].add(target)
                            neighbors[target].add(item.path)
    return _components(proposal, neighbors)


def _components(proposal: Proposal, neighbors: dict[str, set[str]]) -> list[dict[str, Any]]:
    from brain.agency.permissions import digest

    result = []
    unseen = set(neighbors)
    while unseen:
        component, pending = set(), [min(unseen)]
        while pending:
            path = pending.pop()
            if path in component:
                continue
            component.add(path)
            pending.extend(neighbors[path] - component)
        unseen -= component
        files = [f for f in proposal.files if f.path in component]
        result.append({"id": digest(files), "paths": sorted(component)})
    return result
