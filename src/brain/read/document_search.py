"""Search only visible original metadata and policy-controlled text derivatives."""

from brain.index.store import Index
from brain.kernel.access.visibility import Access
from brain.kernel.types import Registry
from brain.read import documents, find
from brain.read.reader import ReadResult, read_note


def search(
    index: Index,
    registry: Registry,
    records: list[ReadResult],
    query: str,
    access: Access,
    purpose: str | None,
) -> list[ReadResult]:
    """Never parse originals during lookup or match hidden extraction text."""
    hits = find.find(
        index, registry, query, types=("source",), access=access, purpose=purpose, limit=100
    )
    digests = set()
    for hit in hits.hits:
        if hit.withheld:
            continue
        source = read_note(index, registry, hit.path, access=access, purpose=purpose)
        if not source.ok or source.withheld:
            continue
        for tag in source.properties.get("tags", []):
            if isinstance(tag, str) and tag.startswith("document-text-"):
                digests.add(tag.removeprefix("document-text-"))
    words = query.casefold().split()
    return [
        r
        for r in records
        if ((asset := documents.metadata(r)) and asset.digest in digests)
        or all(w in str(documents.descriptor(r)).casefold() for w in words)
    ]
