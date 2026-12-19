"""Create, restore and delete encrypted backups."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from brain.kernel.blocks.digest import sha256_bytes, sha256_json
from brain.onboarding import management, vault
from brain.onboarding.setup import local
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.manage.common import CHAT, _cancelled, _vault


@dataclass
class BackupCreate:
    root: Path
    destination: Path

    @property
    def state_digest(self) -> str:
        return sha256_json(
            {
                "root": str(self.root),
                "file": str(self.destination),
                "exists": self.destination.exists(),
            }
        )

    def preview(self) -> dict[str, Any]:
        return {
            "operation": "backup-create",
            "vault": str(self.root),
            "file": str(self.destination),
            "keep": ["Vault and all notes", "Other backups"],
            "notice": "The owner types a new backup password in a private window; it cannot be "
            "recovered. The backup is encrypted and verified before it is registered.",
        }


def plan_backup_create(env: Env, args: dict[str, Any]) -> BackupCreate:
    root = _vault(env)
    chosen = args.get("destination")
    destination = (Path(chosen) if chosen else vault.default_backup(root)).expanduser().resolve()
    if destination.is_relative_to(root.resolve()) or destination.exists():
        raise ValueError("Choose a new backup file outside the vault.")
    if not destination.parent.is_dir():
        raise ValueError("The backup's folder does not exist.")
    return BackupCreate(root, destination)


def apply_backup_create(env: Env, selected: BackupCreate) -> dict[str, Any]:
    password = env.secret("backup-new", str(selected.destination))
    if not password:
        return _cancelled("backed up")
    result = management.create_backup(selected.root, selected.destination, password, consent=CHAT)
    return {"status": "completed", "applied": True, **result}


@dataclass
class BackupRestore:
    archive: Path
    destination: Path
    archive_hash: str

    @property
    def state_digest(self) -> str:
        return sha256_json(
            {
                "archive": self.archive_hash,
                "into": str(self.destination),
                "exists": self.destination.exists(),
            }
        )

    def preview(self) -> dict[str, Any]:
        return {
            "operation": "backup-restore",
            "file": str(self.archive),
            "into": str(self.destination),
            "keep": ["The connected vault is not changed"],
            "notice": "Restores into a new folder only. The owner confirms with a click and types "
            "the backup password in a private window. Switch to the restored vault afterwards "
            "with `manage_plan vault-move`.",
        }


def _registered(path: Path) -> bool:
    return str(path) in management.backups()


def plan_backup_restore(env: Env, args: dict[str, Any]) -> BackupRestore:
    archive = Path(args["archive"]).expanduser()
    if archive.is_symlink() or not archive.is_file():
        raise ValueError("Choose an existing backup file, not a link.")
    archive = archive.resolve()
    destination = local.validate_location(Path(args["folder"]).expanduser())
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("Restore into a new or empty folder.")
    return BackupRestore(archive, destination, sha256_bytes(archive.read_bytes()))


def apply_backup_restore(env: Env, selected: BackupRestore) -> dict[str, Any]:
    lines = [f"Restore backup: {selected.archive}", f"Into new folder: {selected.destination}"]
    if not env.confirm("Restore an encrypted backup", lines):
        return _cancelled("restored")
    password = env.secret("backup-open", str(selected.archive))
    if not password:
        return _cancelled("restored")
    vault.restore_backup(selected.archive, selected.destination, password)
    return {
        "status": "completed",
        "applied": True,
        "restored": str(selected.destination),
        "next_action": f"To use it, run `unibrain manage_plan vault-move --folder "
        f"{selected.destination}`.",
    }


@dataclass
class BackupDelete:
    archive: Path

    @property
    def state_digest(self) -> str:
        return sha256_json(
            {
                "archive": str(self.archive),
                "exists": self.archive.exists(),
                "registered": _registered(self.archive),
            }
        )

    def preview(self) -> dict[str, Any]:
        return {
            "operation": "backup-delete",
            "remove": [str(self.archive)],
            "keep": ["Vault and other backups"],
            "notice": "The owner confirms with a click in a private window. A deleted backup "
            "cannot be restored.",
        }


def plan_backup_delete(env: Env, args: dict[str, Any]) -> BackupDelete:
    archive = Path(args["archive"]).expanduser()
    if archive.is_symlink() or not _registered(archive.resolve()) or not archive.is_file():
        raise ValueError("Select an existing registered backup, not a linked file.")
    return BackupDelete(archive.resolve())


def apply_backup_delete(env: Env, selected: BackupDelete) -> dict[str, Any]:
    if not env.confirm("Delete a backup", [f"Delete: {selected.archive}"]):
        return _cancelled("deleted")
    selected.archive.unlink()
    return {"status": "completed", "applied": True, "deleted": str(selected.archive)}
