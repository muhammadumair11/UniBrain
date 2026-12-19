"""Privacy-aware document discovery, exact selection and verified native retrieval."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from brain.index.store import Index
from brain.kernel.access.purpose import denied
from brain.kernel.access.visibility import Access, Visibility, visibility
from brain.kernel.assets import Asset
from brain.kernel.blocks.digest import sha256_stream
from brain.kernel.io.binary import FsBinaryStore, safe_target
from brain.kernel.notes.catalog import ResolutionStatus
from brain.kernel.types import Registry
from brain.read.reader import ReadResult, read_note


def metadata(result: ReadResult) -> Asset | None:
    """Return validated managed metadata only from a readable document."""
    if not result.ok or result.withheld or result.type != "document":
        return None
    raw = result.properties.get("asset")
    return Asset.model_validate(raw) if raw else None


def documents(
    index: Index, registry: Registry, access: Access, purpose: str | None
) -> list[ReadResult]:
    """List accessible documents without testing hidden text against a query."""
    found = []
    with index.connect(registry) as db:
        rows = db.execute(
            "SELECT path, id, title, sensitivity, frontmatter FROM notes "
            "WHERE type = 'document' ORDER BY path"
        ).fetchall()
    for row in rows:
        fields = json.loads(row["frontmatter"])
        if visibility(row["sensitivity"], access) is not Visibility.FULL or denied(
            fields.get("use_limits"), purpose
        ):
            continue
        if fields.get("encrypted"):
            result = read_note(
                index, registry, row["path"], depth="meta", access=access, purpose=purpose
            )
            if result.ok and not result.withheld:
                found.append(result)
        else:
            found.append(
                ReadResult(
                    ok=True,
                    path=row["path"],
                    id=row["id"],
                    title=row["title"],
                    type="document",
                    sensitivity=row["sensitivity"],
                    properties=fields,
                )
            )
    return found


def select(
    records: list[ReadResult], filters: dict[str, str], *, preferred: bool = False
) -> list[ReadResult]:
    """Filter visible editions; never choose a version by file modification time."""
    found = []
    for result in records:
        asset = metadata(result)
        values = dict(result.properties)
        if asset:
            values.update(asset.model_dump())
        if any(
            str(values.get(key, "")).casefold() != value.casefold()
            for key, value in filters.items()
            if value
        ):
            continue
        found.append(result)
    if preferred:
        designated = [r for r in found if (asset := metadata(r)) and asset.preferred]
        if designated:
            return designated
    return found


def descriptor(result: ReadResult) -> dict[str, Any]:
    """Return visible registration details without exposing content or local paths."""
    asset = metadata(result)
    values = {
        key: result.properties.get(key)
        for key in ("kind", "edition", "status", "previous", "opportunity")
    }
    return {
        "id": result.id,
        "title": result.title,
        "path": result.path,
        **values,
        "asset": asset.model_dump() if asset else None,
    }


def attachment_path(index: Index, registry: Registry, result: ReadResult) -> Path:
    """Resolve a registered attachment and refuse hidden co-references or escapes."""
    if not result.ok or result.withheld or result.type != "document":
        raise ValueError("The document is unavailable in this session.")
    target = str(result.properties.get("file", ""))
    if not target.startswith("[[") or not target.endswith("]]"):
        raise ValueError("The document has no registered attachment.")
    catalog = index.catalog(registry)
    resolved = catalog.resolve(target[2:-2], from_path=result.path or "")
    if resolved.status is not ResolutionStatus.RESOLVED or resolved.path is None:
        raise ValueError("The registered attachment is missing or ambiguous.")
    if metadata(result):
        path = safe_target(index.root, resolved.path)
    else:
        path = (index.root / resolved.path).absolute()
        if not path.resolve().is_relative_to(index.root.resolve()) or any(
            part.startswith(".") or part == "_brain" for part in Path(resolved.path).parts
        ):
            raise ValueError("The legacy attachment path is unsafe.")
        check = path
        while check != index.root.absolute():
            if check.is_symlink() or check.is_junction():
                raise ValueError("Linked attachment destinations are refused.")
            check = check.parent
        entry = catalog.get(resolved.path)
        if entry is None or entry.is_note:
            raise ValueError("A legacy file reference must resolve to an attachment.")
    # One shared file must not provide an alternate read path into a hidden record.
    with index.connect(registry) as db:
        references = db.execute("SELECT src FROM links WHERE dst = ?", (resolved.path,)).fetchall()
    for entry in references:
        if entry["src"] == result.path:
            continue
        other = read_note(index, registry, entry["src"], depth="meta")
        if not other.ok or other.withheld:
            raise ValueError("The attachment is shared with a restricted record.")
    return path


def verify(index: Index, registry: Registry, result: ReadResult) -> tuple[Path, Asset | None]:
    """Check registered bytes before returning any usable file descriptor."""
    path = attachment_path(index, registry, result)
    asset = metadata(result)
    with path.open("rb") as stream:
        digest, size = sha256_stream(stream)
    if asset and (digest != asset.digest or size != asset.size):
        raise ValueError("The attachment changed or is corrupt; retrieve a verified edition.")
    if asset and FsBinaryStore(index.root).verify(asset.digest) != asset.size:
        raise ValueError("The immutable recovery original failed verification.")
    return path, asset
