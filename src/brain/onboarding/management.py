"""Shared local lifecycle operations. No interface owns a second implementation."""

import hashlib
import json
import shutil
import tempfile
import time
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brain.agency import consent
from brain.agency.configuration import PATHS as CONFIG_PATHS
from brain.core import fileio
from brain.core.catalog import Catalog
from brain.core.lock import LOCK_FILE, vault_lock
from brain.core.note import Note
from brain.interfaces.approval_bridge import DISCOVERY, active
from brain.onboarding import gate, installation, vault
from brain.secrets import terminal

SCOPES = (
    "content",
    "vault",
    "settings",
    "onboarding",
    "cache",
    "everything",
    "delete",
    "disconnect",
)
SETTINGS = frozenset(CONFIG_PATHS.values()) | frozenset(
    {
        "_brain/dial.yaml",
        "_brain/privacy.yaml",
        "_brain/autonomy.yaml",
        "_brain/self.yaml",
        "_brain/permissions.yaml",
        "_brain/delegation.yaml",
        "_brain/constitution.yaml",
        "_brain/roles.yaml",
    }
)
TRANSIENT = (
    "_brain/index/",
    "_brain/meaning/",
    "_brain/runtime/",
    "_brain/queue/",
    "_brain/operations/",
    "_brain/views/",
)
COPIES = ("_brain/changelog/", "_brain/history/", "_brain/state/", ".git/")
FULL_RESET_SCOPES = frozenset({"vault", "everything", "delete"})
OBSIDIAN_WINDOW_STATE = frozenset({".obsidian/workspace.json", ".obsidian/workspace-mobile.json"})


def require_owner() -> None:
    if not terminal.interactive() and not consent.allowed():
        raise ValueError("Confirm the exact maintenance action in chat first.")


def _digest(value: bytes | None) -> str:
    return hashlib.sha256(value).hexdigest() if value is not None else "missing"


def journal_path() -> Path:
    return installation.config_path().with_suffix(".pending.json")


def _read(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


def _safe(root: Path) -> Path:
    if root.is_symlink() or (hasattr(root, "is_junction") and root.is_junction()):
        raise ValueError("Choose the actual vault folder, not a linked folder.")
    result = installation.validate_location(root)
    if result == Path(result.anchor) or result == Path.home().resolve():
        raise ValueError("A drive root or home directory cannot be a vault removal target.")
    return result


def state() -> dict[str, Any]:
    result = gate.status()
    if journal_path().exists():
        result = {
            **result,
            "stage": "recovery",
            "ready": False,
            "next_action": "Recover the interrupted management operation before continuing.",
        }
    return result


def _inventory(root: Path) -> dict[str, str]:
    if not root.exists():
        return {}
    return {
        p.relative_to(root).as_posix(): _digest(p.read_bytes())
        for p in vault._plain_files(root)
        if p.relative_to(root).as_posix() not in {LOCK_FILE, "_brain/lifecycle.json"}
        and not p.relative_to(root).as_posix().startswith("_brain/runtime/")
    }


@dataclass
class Plan:
    scope: str
    root: Path | None
    inventory: dict[str, str]
    changes: dict[Path, bytes | None] = field(default_factory=dict)
    expected: dict[Path, str] = field(default_factory=dict)
    keeps: list[str] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)

    def preview(self) -> dict[str, Any]:
        return {
            "operation": self.scope,
            "vault": str(self.root) if self.root else None,
            "remove": [str(p) for p, value in self.changes.items() if value is None],
            "replace": [str(p) for p, value in self.changes.items() if value is not None],
            "keep": self.keeps,
            "notice": "\n".join(
                [
                    "External backups, AI chat history and synced copies are not erased.",
                    *self.notices,
                ]
            ),
        }


def _ephemeral(selected: Plan, path: Path) -> bool:
    """Only generated runtime metadata and full-reset Obsidian window layouts may drift."""
    root = selected.root
    if root is None or not path.is_relative_to(root):
        return False
    relative = path.relative_to(root).as_posix()
    return relative.startswith("_brain/runtime/") or (
        selected.scope in FULL_RESET_SCOPES and relative in OBSIDIAN_WINDOW_STATE
    )


def _validate_preview(selected: Plan) -> None:
    root = selected.root
    if root:
        current = _inventory(root)
        changed = [
            name
            for name in sorted(current.keys() | selected.inventory.keys())
            if current.get(name) != selected.inventory.get(name)
            and not _ephemeral(selected, root / name)
        ]
        if changed:
            shown = ", ".join(changed[:5])
            more = f" (+{len(changed) - 5} more)" if len(changed) > 5 else ""
            raise ValueError(
                f"Vault files changed after preview: {shown}{more}. "
                "Review a fresh plan; nothing was removed."
            )
    for path, expected in selected.expected.items():
        if path.is_symlink():
            raise ValueError(f"A planned file became a link: {path}. Review a fresh plan.")
        if not _ephemeral(selected, path) and _digest(_read(path)) != expected:
            raise ValueError(f"A file changed after preview: {path}. Review a fresh plan.")


def _refresh_temporary_cleanup(selected: Plan) -> None:
    """Capture current temporary files after the owner service has been stopped."""
    root = selected.root
    if root is None or not root.is_dir() or selected.scope in {"cache", "disconnect"}:
        return
    for path in vault._plain_files(root):
        if _ephemeral(selected, path):
            _put(selected, path, None)


def _put(plan: Plan, path: Path, value: bytes | None) -> None:
    if path.is_symlink():
        raise ValueError(f"Linked file cannot be changed: {path}")
    previous = _read(path)
    if previous != value:
        plan.changes[path] = value
        plan.expected[path] = _digest(previous)
    else:
        # Restoring an unchanged starter file cancels an earlier removal in this plan.
        plan.changes.pop(path, None)
        plan.expected.pop(path, None)


def plan(scope: str) -> Plan:
    if scope not in SCOPES:
        raise ValueError("Choose a supported reset scope.")
    if journal_path().exists():
        raise ValueError("Recover the interrupted management operation first.")
    root = installation.bound_vault()
    if root:
        root = _safe(root)
    if scope not in {"everything", "disconnect"} and (
        root is None or not (root / vault.MANIFEST).is_file()
    ):
        raise ValueError("The configured vault is missing. Locate, recreate or disconnect it.")
    inventory = _inventory(root) if root else {}
    result = Plan(scope, root, inventory)
    if scope not in {"cache", "disconnect"}:
        result.notices.append("Temporary service files are cleared after local approvals stop.")
    if scope in FULL_RESET_SCOPES:
        result.notices.append(
            "Obsidian's saved window layout is cleared too, including automatic "
            "layout updates made while you review this reset."
        )
    if root and root.exists() and scope != "disconnect":
        # Validate the manifest and all paths even for selective removals.
        vault.reset_plan(root, vault.TEMPLATE_ROOT)
        template = vault._template_files(vault.TEMPLATE_ROOT)
        protected = set()
        if scope == "content":
            for entry in Catalog.scan(root).notes():
                if entry.type in {
                    "profile",
                    "value",
                    "aspiration",
                    "constitution",
                    "role",
                    "secret",
                }:
                    protected.add(entry.path)
                elif entry.type == "note":
                    fields = Note.parse((root / entry.path).read_text(encoding="utf-8")).fields()
                    tags = fields.get("tags") or []
                    if isinstance(tags, str):
                        tags = [tags]
                    if "ai-boundaries" in tags:
                        protected.add(entry.path)
            result.notices.append(
                "Configuration is kept. Onboarding may reopen if removed optional "
                "records were its only supporting answers."
            )
        for name in inventory:
            remove = scope in {"vault", "everything", "delete"}
            if scope == "cache":
                remove = name.startswith(("_brain/index/", "_brain/meaning/"))
            elif scope == "content":
                remove = name.startswith(
                    tuple(
                        f"{folder}/"
                        for folder in vault.FOLDERS
                        if folder not in {"01 Me", "12 Agency"}
                    )
                    + TRANSIENT
                    + COPIES
                )
            elif scope == "settings":
                remove = name in SETTINGS or name.startswith(TRANSIENT)
            elif scope == "onboarding":
                remove = name.startswith(("_brain/onboarding/", *TRANSIENT))
            if remove and name not in protected:
                _put(result, root / name, None)
        if scope == "vault":
            for name, value in template.items():
                _put(result, root / name, value)
            _put(
                result,
                root / vault.MANIFEST,
                (
                    json.dumps(
                        {"version": 1, "files": {n: _digest(v) for n, v in template.items()}}
                    )
                    + "\n"
                ).encode(),
            )
        elif scope in {"settings", "onboarding"}:
            # Existing answers remain; the gate must recheck configuration and owner finish.
            choices = gate.decisions(root)
            choices = {"opened": choices["opened"]} if "opened" in choices else {}
            _put(result, root / gate.DECISIONS, (json.dumps(choices) + "\n").encode())
            if scope == "onboarding":
                _put(
                    result,
                    root / "_brain/onboarding/recipe.md",
                    template["_brain/onboarding/recipe.md"],
                )
        # Runtime data is invalidated for operations that change configuration or records.
        if scope != "cache":
            for p in vault._plain_files(root):
                if p.relative_to(root).as_posix().startswith("_brain/runtime/"):
                    _put(result, p, None)
    if scope in {"everything", "disconnect", "delete"}:
        if scope != "delete":
            from brain.onboarding.integration_cleanup import prepare

            for path, replacement in prepare(root).items():
                _put(result, path, replacement)
        _put(result, installation.config_path(), None)
    result.keeps = {
        "content": [
            "Profile and seat records in 01 Me and 12 Agency",
            "Settings, master password and secrets",
            "Vault location; external backups (local change history is removed)",
        ],
        "vault": ["Vault folder and installation binding", "External client configuration"],
        "cache": ["All notes, attachments, settings, credentials and history"],
        "settings": [
            "Notes, attachments, master password and secrets",
            "History and existing personal answers",
        ],
        "onboarding": [
            "Existing notes and personal answers for review",
            "Settings, passwords and attachments",
        ],
        "disconnect": [
            "Vault and all notes",
            "Source code, dependencies and unrelated client settings",
        ],
        "everything": [
            "Source code and dependencies",
            "External backups and unrelated client settings",
        ],
        "delete": ["Source code, external client configuration and external backups"],
    }[scope]
    return result


def stop_service(root: Path) -> None:
    """Invalidate discovery so the owner service exits its own polling loop."""
    require_owner()
    if not root.exists():
        return
    from brain.interfaces import approval_bridge

    if approval_bridge.recent(approval_bridge.read(root).get("starting_at")):
        raise ValueError("Approval service is still starting. Retry when startup has finished.")
    was_active = active(root)
    if not (root / DISCOVERY).exists():
        return
    with vault_lock(root, by="owner"):
        current = approval_bridge.read(root)
        if was_active:
            approval_bridge.write(root, DISCOVERY, {**current, "stop_requested": True})
        else:
            (root / DISCOVERY).unlink(missing_ok=True)
    if was_active:
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            if approval_bridge.read(root).get("instance") != current.get("instance"):
                return
            time.sleep(0.1)
        raise ValueError(
            "Approval service has not stopped yet. Retry after it exits; nothing was removed."
        )


def record_plan(ref: str, *, forget: bool = False) -> Plan:
    """Exact record removal; never infer that other notes on the same topic should go."""
    from brain.write.edit import locate

    root = installation.bound_vault()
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


def execute(selected: Plan) -> dict[str, Any]:
    """Apply exactly the preview, journaling originals for rollback after interruption."""
    require_owner()
    root = selected.root
    if installation.bound_vault() != root:
        raise ValueError("The configured vault changed after preview. Review again.")
    if root and _safe(root) != root:
        raise ValueError("The vault location changed.")
    _validate_preview(selected)
    if root:
        stop_service(root)
    _refresh_temporary_cleanup(selected)
    journal = journal_path()
    journal.parent.mkdir(parents=True, exist_ok=True)
    stash = Path(tempfile.mkdtemp(prefix="unibrain-rollback-", dir=journal.parent))
    entries = []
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
            }
        )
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
        with vault_lock(root, by="owner") if root and root.is_dir() else nullcontext():
            _validate_preview(selected)
            for i, (path, value) in enumerate(selected.changes.items()):
                if path.is_symlink():
                    raise ValueError("A planned file became a link. Review a fresh plan.")
                if (
                    not _ephemeral(selected, path)
                    and _digest(_read(path)) != selected.expected[path]
                ):
                    raise ValueError(
                        f"A planned file changed during execution: {path}. Review again."
                    )
                # Mark intent first: recovery also handles a crash between mutation and receipt.
                packet["done"].append(i)
                fileio.replace(journal.parent, journal.name, json.dumps(packet))
                if value is None:
                    path.unlink(missing_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(value)
        if root and root.exists() and selected.scope in {"everything", "delete"}:
            (root / LOCK_FILE).unlink(missing_ok=True)
            # Only remove empty directories; an unexpected new file is never recursively erased.
            for directory in sorted(
                (p for p in root.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True
            ):
                directory.rmdir()
            root.rmdir()
    except Exception:
        recover()
        raise
    journal.unlink()
    shutil.rmtree(stash)
    return {
        "completed": selected.scope,
        "vault": str(root) if root else None,
        "next_action": "Run uv run unibrain manage to set up again."
        if selected.scope in {"vault", "everything", "disconnect", "delete"}
        else "Review onboarding status before continuing.",
    }


def recover() -> dict[str, Any]:
    require_owner()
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
    from brain.onboarding import clients

    root = _safe(Path(packet["root"])) if packet.get("root") else None
    source = installation.installation_root().resolve()
    allowed_files = {
        installation.config_path().resolve(),
        *(p.resolve() for p in clients.detected().values()),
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
    # Refuse to overwrite a later edit during recovery.
    for i in packet["done"]:
        entry = packet["entries"][i]
        if _digest(_read(Path(entry["path"]))) not in {entry["before"], entry["after"]}:
            raise ValueError("A file was edited after interruption. Resolve it before recovery.")
    for i in reversed(packet["done"]):
        entry = packet["entries"][i]
        target = Path(entry["path"])
        if entry["backup"]:
            source = stash / str(i)
            if _digest(_read(source)) != entry["before"]:
                raise ValueError("Recovery copy is missing or changed.")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
        else:
            target.unlink(missing_ok=True)
    path.unlink()
    shutil.rmtree(stash)
    return {"recovered": True, "message": "Restored the state before the interrupted operation."}


def backup_registry() -> Path:
    return installation.config_path().with_suffix(".backups.json")


def backups() -> list[str]:
    path = backup_registry()
    return json.loads(path.read_text()) if path.exists() else []


def create_backup(root: Path, destination: Path, password: str) -> dict[str, Any]:
    require_owner()
    root = _safe(root)
    vault.backup(root, destination, password)
    path = backup_registry()
    values = list(dict.fromkeys([*backups(), str(destination.resolve())]))
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(values)
    if path.exists():
        fileio.replace(path.parent, path.name, text)
    else:
        fileio.write_new(path.parent, path.name, text)
    return {"backup": str(destination.resolve()), "verified": True}
