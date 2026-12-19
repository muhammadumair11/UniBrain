"""The lifecycle plan: what may change, its preview checks, and the recovery journal."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brain.agency.configuration import PATHS as CONFIG_PATHS
from brain.kernel.blocks.digest import sha256_bytes
from brain.kernel.blocks.paths import file_hashes
from brain.kernel.context import Consent
from brain.kernel.io.lock import LOCK_FILE
from brain.onboarding import gate
from brain.onboarding.setup import local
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


def require_owner(*, consent: Consent | None = None) -> None:
    if not terminal.interactive() and consent is None:
        raise ValueError("Confirm the exact maintenance action in chat first.")


def _digest(value: bytes | None) -> str:
    return sha256_bytes(value) if value is not None else "missing"


def journal_path() -> Path:
    return local.config_path().with_suffix(".pending.json")


def _read(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


def _safe(root: Path) -> Path:
    if root.is_symlink() or (hasattr(root, "is_junction") and root.is_junction()):
        raise ValueError("Choose the actual vault folder, not a linked folder.")
    result = local.validate_location(root)
    if result == Path(result.anchor) or result == Path.home().resolve():
        raise ValueError("A drive root or home directory cannot be a vault removal target.")
    return result


def state() -> dict[str, Any]:
    result = gate.status(index=None)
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
    return file_hashes(
        root, skip={LOCK_FILE, "_brain/lifecycle.json"}, skip_prefixes=("_brain/runtime/",)
    )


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
