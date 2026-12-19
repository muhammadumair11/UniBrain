"""Plan removing unused attachments, or one or more records with their links."""

import json
from pathlib import Path, PurePosixPath

from brain.history import asset_journal, binary, changelog
from brain.kernel.blocks.paths import plain_files
from brain.kernel.io import fileio
from brain.kernel.notes.catalog import Catalog
from brain.kernel.notes.links import body_links, property_links
from brain.kernel.notes.note import Note
from brain.onboarding import vault
from brain.onboarding.management.core import (
    TRANSIENT,
    Plan,
    _digest,
    _inventory,
    _put,
    _safe,
    journal_path,
)
from brain.onboarding.setup import local
from brain.write import queue


def _attachment_files(root: Path, name: str) -> list[Path]:
    """Check one selected attachment path and list the plain files it covers."""
    relative = PurePosixPath(name)
    if (
        "\\" in name
        or ":" in name
        or relative.is_absolute()
        or len(relative.parts) < 2
        or relative.parts[0] != "Attachments"
        or any(part in {".", ".."} for part in name.split("/"))
    ):
        raise ValueError(
            "Select paths strictly inside Attachments; no traversal or absolute paths."
        )
    target = root.joinpath(*relative.parts)
    if not target.resolve().is_relative_to(root / "Attachments"):
        raise ValueError("The attachment path escapes Attachments.")
    for parent in (target, *target.parents):
        if parent == root:
            break
        if parent.is_symlink() or (hasattr(parent, "is_junction") and parent.is_junction()):
            raise ValueError("Linked attachment paths cannot be removed.")
    if not target.exists():
        raise ValueError("A selected attachment no longer exists; review a fresh selection.")
    return plain_files(target) if target.is_dir() else [target]


def _refuse_referenced(root: Path, selected: set[Path]) -> None:
    """Refuse notes and attachments that any note still links to."""
    catalog = Catalog.scan(root)
    names = {path.relative_to(root).as_posix().casefold() for path in selected}
    if asset_journal.pending(root):
        raise ValueError("Recover the interrupted asset transaction before attachment cleanup.")
    changes = (file for change in changelog.read_log(root) for file in change.files)
    proposals = (file for proposal in queue.list_proposals(root) for file in proposal.files)
    for files in (changes, proposals):
        if any(
            file.path.casefold() in names and binary.is_binary(file.before, file.after)
            for file in files
        ):
            raise ValueError("A selected asset is retained by history or a pending proposal.")
    if any(entry.is_note and entry.path.casefold() in names for entry in catalog.notes()):
        raise ValueError("Use record maintenance for Markdown notes.")
    # Inspect references inside the engine, without disclosing restricted note bodies or titles.
    for entry in catalog.notes():
        text = fileio.read_text(root, entry.path)
        if text is None:
            continue
        note = Note.parse(text)
        for link in body_links(note.body) + property_links(note.fields()):
            resolved = catalog.resolve(link, entry.path).path
            if resolved is not None and resolved.casefold() in names:
                raise ValueError(
                    "A selected attachment is still referenced. Repair its links first."
                )


def attachment_plan(paths: list[str]) -> Plan:
    """Preview explicit attachment files/folders; refuse live references and path escapes."""
    if not isinstance(paths, list) or not paths or any(not isinstance(p, str) for p in paths):
        raise ValueError("Supply a nonempty list of vault-relative attachment paths.")
    root = local.bound_vault()
    if root is None or not (root / vault.MANIFEST).is_file():
        raise ValueError("Connect an existing vault first.")
    root = _safe(root)
    if journal_path().exists():
        raise ValueError("Recover the interrupted operation first.")
    selected: set[Path] = set()
    for name in paths:
        selected.update(_attachment_files(root, name))
    if not selected:
        raise ValueError("The selection contains no attachment files.")
    _refuse_referenced(root, selected)
    result = Plan("delete-attachments", root, _inventory(root))
    manifest = [
        {
            "path": path.relative_to(root).as_posix(),
            "sha256": _digest(path.read_bytes()),
            "bytes": path.stat().st_size,
        }
        for path in sorted(selected)
    ]
    payload = json.dumps({"version": 1, "removed": manifest}, sort_keys=True, indent=2).encode()
    receipt = root / "_brain/state/attachment-cleanups" / (_digest(payload)[:32] + ".json")
    for path in sorted(selected):
        _put(result, path, None)
    _put(result, receipt, payload)
    result.keeps = ["All unselected files, notes, settings and history", "External source copies"]
    result.notices = [
        "Only the listed attachment files are removed. No recursive directory deletion is used.",
        "A hash/size receipt is retained; it does not contain recoverable file contents.",
    ]
    return result


def record_plan(ref: str, *, forget: bool = False) -> Plan:
    """Exact record removal; never infer that other notes on the same topic should go."""
    from brain.write.edit import locate

    root = local.bound_vault()
    if root is None or not (root / vault.MANIFEST).is_file():
        raise ValueError("Connect an existing vault first.")
    root = _safe(root)
    catalog = Catalog.scan(root)
    selected_path, problem = locate(catalog, ref)
    if problem is not None or selected_path is None:
        raise ValueError("Choose an unambiguous record title, ID or vault-relative path.")
    entry = catalog.get(selected_path)
    if entry is None or not entry.is_note:
        raise ValueError("Select a Markdown record. Attachments are handled separately.")
    if journal_path().exists():
        raise ValueError("Recover the interrupted operation first.")
    result = Plan("forget-record" if forget else "delete-record", root, _inventory(root))
    _put(result, root / entry.path, None)
    if forget and entry.type == "secret" and entry.id:
        from brain.secrets.store import _record

        _put(result, root / _record(entry.id)[0], None)
    for name in result.inventory:
        if name.startswith(("_brain/index/", "_brain/meaning/")) or (
            forget and name.startswith((*TRANSIENT, "_brain/state/", ".git/"))
        ):
            _put(result, root / name, None)
        elif forget and name.startswith("_brain/changelog/"):
            path = root / name
            lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
            retained = []
            for line in lines:
                value = json.loads(line)
                matching = any(item.get("path") == entry.path for item in value.get("files", []))
                matching = matching or (entry.id is not None and value.get("note_id") == entry.id)
                if not matching:
                    retained.append(line)
            _put(result, path, "".join(retained).encode() if retained else None)
    result.keeps = [
        "Other current notes and attachments, including manually copied text",
        "External backups, exports and AI chat history",
    ]
    if forget:
        result.notices.append(
            "Matching change-log entries are removed; this loses undo for any "
            "other records in those same entries. All local Git history and "
            "pending proposals are cleared to prevent restoration."
        )
    else:
        result.keeps.append(
            "Local change history and Git copies remain; use forget record to purge them."
        )
    return result


def records_plan(refs: list[str]) -> Plan:
    """Exact multi-record removal; never infer that other notes on the same topic should go."""
    from brain.write.edit import locate

    root = local.bound_vault()
    if root is None or not (root / vault.MANIFEST).is_file():
        raise ValueError("Connect an existing vault first.")
    root = _safe(root)
    if not refs:
        raise ValueError("Choose at least one record.")
    if journal_path().exists():
        raise ValueError("Recover the interrupted operation first.")
    catalog = Catalog.scan(root)
    selected = []
    seen: set[str] = set()
    for ref in refs:
        selected_path, problem = locate(catalog, ref)
        if problem is not None or selected_path is None:
            raise ValueError(f"Choose an unambiguous record: {ref}")
        entry = catalog.get(selected_path)
        if entry is None or not entry.is_note:
            raise ValueError(f"Select Markdown records only: {ref}")
        if entry.path.casefold() in seen:
            continue
        seen.add(entry.path.casefold())
        selected.append(entry)
    result = Plan("delete-records", root, _inventory(root))
    for entry in selected:
        _put(result, root / entry.path, None)
    for name in result.inventory:
        if name.startswith(("_brain/index/", "_brain/meaning/")):
            _put(result, root / name, None)
    result.keeps = [
        "Other current notes and attachments, including manually copied text",
        "External backups, exports and AI chat history",
        "Local change history and Git copies remain; use forget record to purge them.",
    ]
    return result
