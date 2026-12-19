"""Apply a previewed lifecycle plan with a journal, and recover an interrupted one."""

import json
import os
import shutil
import stat
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from brain.kernel.context import Consent
from brain.kernel.io import fileio
from brain.kernel.io.lock import LOCK_FILE, vault_lock
from brain.onboarding.management.core import (
    Plan,
    _digest,
    _ephemeral,
    _read,
    _safe,
    _validate_preview,
    journal_path,
    require_owner,
)
from brain.onboarding.management.reset import _refresh_temporary_cleanup
from brain.onboarding.service_discovery import DISCOVERY, active
from brain.onboarding.setup import local


def stop_service(root: Path, *, consent: Consent | None = None) -> None:
    """Invalidate discovery so the owner service exits its own polling loop."""
    require_owner(consent=consent)
    if not root.exists():
        return
    from brain.onboarding import service_discovery

    if service_discovery.recent(service_discovery.read(root).get("starting_at")):
        raise ValueError("Approval service is still starting. Retry when startup has finished.")
    was_active = active(root)
    if not (root / DISCOVERY).exists():
        return
    with vault_lock(root, by="owner"):
        current = service_discovery.read(root)
        if was_active:
            service_discovery.write(root, DISCOVERY, {**current, "stop_requested": True})
        else:
            (root / DISCOVERY).unlink(missing_ok=True)
    if was_active:
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            if service_discovery.read(root).get("instance") != current.get("instance"):
                return
            time.sleep(0.1)
        raise ValueError(
            "Approval service has not stopped yet. Retry after it exits; nothing was removed."
        )


def _journal_entries(selected: Plan, stash: Path) -> list[dict[str, Any]]:
    """Copy every original into the stash and describe each planned change for rollback."""
    entries: list[dict[str, Any]] = []
    for i, (path, value) in enumerate(selected.changes.items()):
        before = _read(path)
        if before is not None:
            (stash / str(i)).write_bytes(before)
        entries.append(
            {
                "path": str(path),
                "backup": str(stash / str(i)) if before is not None else None,
                "after": _digest(value),
                "before": _digest(before),
                "mode": path.stat().st_mode
                if before is not None and selected.scope == "delete-attachments"
                else None,
            }
        )
    return entries


def _apply_change(
    selected: Plan, i: int, path: Path, value: bytes | None, packet: dict[str, Any], journal: Path
) -> None:
    if path.is_symlink():
        raise ValueError("A planned file became a link. Review a fresh plan.")
    if not _ephemeral(selected, path) and _digest(_read(path)) != selected.expected[path]:
        raise ValueError(f"A planned file changed during execution: {path}. Review again.")
    # Mark intent first: recovery also handles a crash between mutation and receipt.
    packet["done"].append(i)
    fileio.replace(journal.parent, journal.name, json.dumps(packet))
    if value is None:
        if (
            selected.scope == "delete-attachments"
            and os.name == "nt"
            and path.exists()
            and not path.stat().st_mode & stat.S_IWRITE
        ):
            path.chmod(path.stat().st_mode | stat.S_IWRITE)
        path.unlink(missing_ok=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)


def _history_files(
    selected: Plan, root: Path, tracked: set[str], entries: list[dict[str, Any]]
) -> list[Any]:
    """The change-log entries for removed records that the vault history tracked."""
    from brain.history.changelog import FileChange

    history_files: list[Any] = []
    for i, (path, value) in enumerate(selected.changes.items()):
        if not path.is_relative_to(root):
            continue
        relative = path.relative_to(root).as_posix()
        if relative not in tracked:
            continue
        backup = entries[i]["backup"]
        before_text = Path(backup).read_text(encoding="utf-8") if backup else None
        after_text = value.decode("utf-8") if value is not None else None
        history_files.append(FileChange(relative, before_text, after_text))
    return history_files


def _apply_all(
    selected: Plan,
    root: Path | None,
    entries: list[dict[str, Any]],
    packet: dict[str, Any],
    journal: Path,
) -> list[Any]:
    """Apply every change under the vault lock; return the change-log entries to record."""
    history_files: list[Any] = []
    with vault_lock(root, by="owner") if root and root.is_dir() else nullcontext():
        _validate_preview(selected)
        from brain.history import observe as observation

        tracked = set(observation.note_paths(root)) if root and root.is_dir() else set()
        for i, (path, value) in enumerate(selected.changes.items()):
            _apply_change(selected, i, path, value, packet, journal)
        if root and tracked and selected.scope in {"delete-record", "delete-records"}:
            history_files.extend(_history_files(selected, root, tracked, entries))
    if root and root.exists() and selected.scope in {"everything", "delete"}:
        (root / LOCK_FILE).unlink(missing_ok=True)
        # Only remove empty directories; an unexpected new file is never recursively erased.
        for directory in sorted(
            (p for p in root.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True
        ):
            directory.rmdir()
        root.rmdir()
    return history_files


def execute(selected: Plan, *, consent: Consent | None = None) -> dict[str, Any]:
    """Apply exactly the preview, journaling originals for rollback after interruption."""
    require_owner(consent=consent)
    root = selected.root
    if local.bound_vault() != root:
        raise ValueError("The configured vault changed after preview. Review again.")
    if root and _safe(root) != root:
        raise ValueError("The vault location changed.")
    _validate_preview(selected)
    if root and selected.scope != "delete-attachments":
        stop_service(root, consent=consent)
    _refresh_temporary_cleanup(selected)
    journal = journal_path()
    journal.parent.mkdir(parents=True, exist_ok=True)
    stash = Path(tempfile.mkdtemp(prefix="unibrain-rollback-", dir=journal.parent))
    entries = _journal_entries(selected, stash)
    packet: dict[str, Any] = {
        "version": 1,
        "scope": selected.scope,
        "root": str(root) if root else None,
        "stash": str(stash),
        "entries": entries,
        "done": [],
    }
    try:
        fileio.write_new(journal.parent, journal.name, json.dumps(packet))
    except BaseException:
        shutil.rmtree(stash)
        raise
    try:
        history_files = _apply_all(selected, root, entries, packet, journal)
    except Exception:
        recover(consent=consent)
        raise
    journal.unlink()
    shutil.rmtree(stash)
    if root and history_files:
        from brain.history.changelog import record_applied

        record_applied(
            root,
            op=selected.scope,
            by="owner",
            files=history_files,
            details={"scope": selected.scope, "records": len(history_files)},
            consent=consent,
        )
    return {
        "completed": selected.scope,
        "vault": str(root) if root else None,
        "next_action": "Run `uv run unibrain setup_status` to set up again."
        if selected.scope in {"vault", "everything", "disconnect", "delete"}
        else "Review onboarding status before continuing.",
    }


def _check_recovery_targets(packet: dict[str, Any]) -> None:
    """Refuse a journal naming a path outside this installation, its clients and its vault."""
    from brain.onboarding.setup import clients
    from brain.onboarding.setup.env import Env

    root = _safe(Path(packet["root"])) if packet.get("root") else None
    source = local.installation_root().resolve()
    allowed_files = {
        local.config_path().resolve(),
        *(p.resolve() for p in clients.detected(Env.current()).values()),
        *(source / name for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md")),
    }
    generated = (source / ".agents/skills", source / ".claude/skills")
    for entry in packet["entries"]:
        target = Path(entry["path"])
        if target.is_symlink() or any(p.is_symlink() for p in target.parents):
            raise ValueError("A recovery target became a linked path.")
        absolute = target.resolve()
        if not (
            absolute in allowed_files
            or (root is not None and absolute.is_relative_to(root))
            or any(absolute.is_relative_to(folder) for folder in generated)
        ):
            raise ValueError("Recovery target is outside this installation and its vault.")


def _restore_entry(stash: Path, i: int, entry: dict[str, Any]) -> None:
    target = Path(entry["path"])
    if entry["backup"]:
        source = stash / str(i)
        if _digest(_read(source)) != entry["before"]:
            raise ValueError("Recovery copy is missing or changed.")
        target.parent.mkdir(parents=True, exist_ok=True)
        if _digest(_read(target)) != entry["before"]:
            target.write_bytes(source.read_bytes())
        if entry.get("mode") is not None:
            target.chmod(entry["mode"])
    else:
        target.unlink(missing_ok=True)


def recover(*, consent: Consent | None = None) -> dict[str, Any]:
    require_owner(consent=consent)
    path = journal_path()
    if not path.exists():
        return {"recovered": False, "message": "No interrupted operation."}
    packet = json.loads(path.read_text())
    stash = Path(packet["stash"])
    if stash.parent.resolve() != path.parent.resolve() or not stash.name.startswith(
        "unibrain-rollback-"
    ):
        raise ValueError("Invalid recovery directory. Inspect it locally before continuing.")
    if stash.is_symlink():
        raise ValueError("Recovery directory cannot be linked.")
    _check_recovery_targets(packet)
    # Refuse to overwrite a later edit during recovery.
    for i in packet["done"]:
        entry = packet["entries"][i]
        if _digest(_read(Path(entry["path"]))) not in {entry["before"], entry["after"]}:
            raise ValueError("A file was edited after interruption. Resolve it before recovery.")
    for i in reversed(packet["done"]):
        _restore_entry(stash, i, packet["entries"][i])
    path.unlink()
    shutil.rmtree(stash)
    return {"recovered": True, "message": "Restored the state before the interrupted operation."}
