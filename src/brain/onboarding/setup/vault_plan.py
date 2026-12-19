"""Plan the vault step: check the chosen folder and say exactly what setup would do there.

The mode comes from the folder itself, never from the caller: a new or empty folder is created,
an existing Obsidian vault is adopted (its notes and settings kept), and an existing UniBrain
vault is only connected. The same plan is computed again just before applying, and its state
digest must match the one the owner approved.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from brain.kernel.blocks.digest import sha256_json
from brain.onboarding import vault
from brain.onboarding.setup.discovery import MANIFEST, sync_service
from brain.onboarding.setup.env import Env

SHOWN_FILES = 15


def check_folder(env: Env, folder: Path) -> Path:
    """The resolved folder, or a refusal that says what to choose instead."""
    if not folder.is_absolute():
        raise ValueError("Give the vault folder as a full path.")
    if folder.is_symlink() or (hasattr(folder, "is_junction") and folder.is_junction()):
        raise ValueError("Choose the actual vault folder, not a linked folder.")
    root = folder.resolve()
    source = env.source.resolve()
    if root.is_relative_to(source) or source.is_relative_to(root):
        raise ValueError("Choose a vault outside the UniBrain source checkout.")
    if root == Path(root.anchor) or root == env.home.resolve():
        raise ValueError("Choose a folder of its own, not a drive or the home folder.")
    return root


def mode_of(root: Path) -> str:
    if (root / MANIFEST).is_file() and (root / ".obsidian").is_dir():
        return "connect"
    if not root.exists() or (root.is_dir() and not any(root.iterdir())):
        return "create"
    if root.is_dir() and (root / ".obsidian").is_dir():
        return "adopt"
    raise ValueError("Choose a new or empty folder, or an existing Obsidian vault.")


@dataclass(frozen=True)
class VaultPlan:
    root: Path
    mode: str
    name: str | None
    adds: tuple[str, ...]
    keeps: int
    bound: Path | None

    @property
    def state_digest(self) -> str:
        """What the owner approved: target, mode, binding and the exact files to add."""
        return sha256_json(
            {
                "root": str(self.root),
                "mode": self.mode,
                "name": self.name,
                "adds": list(self.adds),
                "keeps": self.keeps,
                "bound": str(self.bound) if self.bound else None,
            },
            sort_keys=True,
        )

    def preview(self) -> dict[str, Any]:
        effect = {
            "create": "Create a new UniBrain vault in this folder and connect it.",
            "adopt": "Add UniBrain to this Obsidian vault. Existing notes and settings stay "
            "untouched; only the files listed are added.",
            "connect": "Connect this existing UniBrain vault. No files are added.",
        }[self.mode]
        notices = []
        if service := sync_service(self.root):
            notices.append(
                f"This folder syncs with {service}. Sync can conflict with UniBrain's history "
                "and file locks; a folder that is not synced is safer."
            )
        notices.append("The master password is set next, privately, never in chat.")
        return {
            "step": "vault-setup",
            "folder": str(self.root),
            "mode": self.mode,
            "effect": effect,
            "owner_name": self.name,
            "adds": len(self.adds),
            "adds_shown": list(self.adds[:SHOWN_FILES]),
            "keeps_existing_files": self.keeps,
            "notices": notices,
        }


def plan(env: Env, folder: Path, name: str | None) -> VaultPlan:
    """Check the folder and work out the step; changes nothing."""
    root = check_folder(env, folder)
    bound = env.bound_vault()
    if bound is not None and bound != root:
        raise ValueError(
            "This installation already has a vault. Moving to another one is done by the "
            "owner: `uv run unibrain setup --rebind` in their own terminal."
        )
    mode = mode_of(root)
    clean = (name or "").strip()
    if mode != "connect" and not clean:
        raise ValueError("Ask the owner for their name; the new vault records it.")
    if mode == "create":
        adds: list[str] = ["(the standard UniBrain vault: folders, types, templates, guides)"]
        keeps = 0
    elif mode == "adopt":
        adds = vault.adopt_additions(root, vault.TEMPLATE_ROOT, clean)
        keeps = sum(1 for p in root.rglob("*") if p.is_file())
    else:
        adds, keeps = [], sum(1 for p in root.rglob("*") if p.is_file())
    return VaultPlan(root, mode, clean or None, tuple(adds), keeps, bound)
