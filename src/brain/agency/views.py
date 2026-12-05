"""Owner-created local sharing cards and metadata-only export audit."""

import json
import re
from pathlib import Path
from typing import Any
from uuid import uuid4

from brain.agency import policy, settings
from brain.core import fileio
from brain.core.catalog import Catalog
from brain.core.lock import vault_lock
from brain.core.types import Registry
from brain.history import changelog
from brain.index.store import open_index
from brain.read import reader
from brain.read.purpose import denied
from brain.read.visibility import Access

FOLDER = "_brain/state/exports"
AUDIT_OPS = {"view_export", "view_revoke"}
LEVEL = {"public": 0, "personal": 1, "confidential": 2, "secret": 3}


def _card(root: Path, registry: Registry, ref: str, access: Access) -> dict[str, Any]:
    note = reader.read_note(root, registry, ref)
    if not note.ok or note.withheld or note.type != "view":
        raise ValueError("Choose an available view record.")
    fields = note.properties
    purpose = fields.get("purpose")
    types = fields.get("includes_types")
    tags = fields.get("include_tags", [])
    ceiling = fields.get("max_sensitivity", "public")
    selected = fields.get("include_fields", ["summary_hint"])
    if (
        not isinstance(purpose, str)
        or not purpose.strip()
        or not isinstance(types, list)
        or not types
        or not all(isinstance(name, str) and name in registry for name in types)
        or not isinstance(ceiling, str)
        or ceiling not in ("public", "personal", "confidential")
        or not isinstance(tags, list)
        or not all(isinstance(tag, str) for tag in tags)
        or not isinstance(selected, list)
        or not all(isinstance(name, str) for name in selected)
    ):
        raise ValueError("The view definition is incomplete or invalid.")
    if ceiling == "confidential" and not access.confidential:
        raise ValueError("Run this export with the local owner unlock for confidential access.")
    wanted = {tag.lstrip("#").casefold() for tag in tags}
    records = []
    with open_index(root, registry) as db:
        candidates = db.execute(
            "SELECT path, type, sensitivity FROM notes ORDER BY path"
        ).fetchall()
    for row in candidates:
        if row["type"] not in types or LEVEL[row["sensitivity"]] > LEVEL[ceiling]:
            continue
        item = reader.read_note(root, registry, row["path"], access=access, purpose=purpose)
        if (
            not item.ok
            or item.withheld
            or item.type not in types
            or LEVEL.get(item.sensitivity or "secret", 3) > LEVEL[ceiling]
            or denied(item.properties.get("use_limits"), purpose)
        ):
            continue
        raw_tags = item.properties.get("tags", [])
        if isinstance(raw_tags, str):
            raw_tags = raw_tags.split()
        actual = (
            {tag.lstrip("#").casefold() for tag in raw_tags if isinstance(tag, str)}
            if (isinstance(raw_tags, list))
            else set()
        )
        if not wanted <= actual:
            continue
        records.append(
            {
                "title": item.title,
                "type": item.type,
                "sensitivity": item.sensitivity,
                "fields": {
                    name: item.properties[name]
                    for name in selected
                    if name in item.properties and name not in {"use_limits", "encrypted"}
                },
            }
        )
    return {"view": note.title, "purpose": purpose, "records": records}


def export(
    root: Path,
    registry: Registry,
    ref: str,
    *,
    format: str,
    access: Access,
    preview: bool,
    by: str = "owner",
) -> tuple[dict[str, Any], str | None]:
    with vault_lock(root, by=by):
        if settings.privacy(root) == "strict":
            raise policy.PolicyError("Sharing views is off under the strict privacy profile.")
        clauses = policy.constitution_rules(root, Catalog.scan(root))
        policy.check_red_lines(clauses, "view_export", {"type": "view"}, set(), "owner")
        card = _card(root, registry, ref, access)
        if preview:
            return card, None
        export_id = uuid4().hex
        path = f"{FOLDER}/{export_id}.{format}"
        if format == "json":
            content = json.dumps(card, ensure_ascii=False, indent=2, default=str) + "\n"
        else:
            lines = [f"# {card['view']}", f"Purpose: {card['purpose']}"]
            for item in card["records"]:
                lines.extend(("", f"## {item['title']}", f"Type: {item['type']}"))
                lines.extend(f"- {key}: {value}" for key, value in item["fields"].items())
            content = "\n".join(lines) + "\n"
        fileio.write_new(root, path, content)
        try:
            change = changelog.apply_changes(
                root,
                op="view_export",
                by=by,
                files=[],
                details={
                    "export_id": export_id,
                    "path": path,
                    "count": len(card["records"]),
                },
            )
        except Exception:
            fileio.remove(root, path)
            raise
        return {"export_id": export_id, "path": path, "count": len(card["records"])}, change.id


def revoke(root: Path, export_id: str, *, by: str = "owner") -> tuple[dict[str, Any], str | None]:
    if not re.fullmatch(r"[a-f0-9]{32}", export_id):
        raise ValueError("Use the export ID returned by view export.")
    with vault_lock(root, by=by):
        events = [
            entry
            for entry in changelog.read_log(root)
            if entry.op in AUDIT_OPS and entry.details.get("export_id") == export_id
        ]
        if not events:
            raise KeyError(export_id)
        latest = events[-1]
        if latest.op == "view_revoke":
            return {"export_id": export_id, "revoked": True}, latest.id
        path = next(
            (
                f"{FOLDER}/{export_id}.{ext}"
                for ext in ("md", "json")
                if latest.details.get("path") == f"{FOLDER}/{export_id}.{ext}"
            ),
            None,
        )
        if path is None:
            raise ValueError("The export audit does not have a valid file path.")
        content = fileio.read_text(root, path)
        if content is not None:
            fileio.remove(root, path)
        try:
            change = changelog.apply_changes(
                root,
                op="view_revoke",
                by=by,
                files=[],
                details={"export_id": export_id, "path": path},
            )
        except Exception:
            if content is not None:
                fileio.write_new(root, path, content)
            raise
        return {"export_id": export_id, "revoked": True}, change.id
