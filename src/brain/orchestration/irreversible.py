"""The owner's private Confirm click and backup offer before an irreversible reset (D19).

A full reset or vault deletion decided in chat still needs the owner's click in the private
window, which the AI cannot give. Before it runs, UniBrain makes an encrypted backup next to the
vault (its password typed in the same window) unless the owner's words in chat say "without
backup".
"""

from __future__ import annotations

from typing import Any

from brain.kernel.context import Consent
from brain.onboarding import management, vault
from brain.onboarding.management.core import FULL_RESET_SCOPES
from brain.onboarding.setup.env import Env

SKIP_BACKUP = "without backup"
TITLES = {
    "vault": "Reset the vault to a fresh start",
    "everything": "Reset everything: vault, settings and connections",
    "delete": "Delete the vault folder",
}


def needs_click(scope: str) -> bool:
    return scope in FULL_RESET_SCOPES


def guard(selected: management.Plan, confirmation: str, consent: Consent | None) -> dict[str, Any]:
    """Ask for the click and make the backup; returns what happened, ``proceed`` first."""
    env = Env.current()
    root = selected.root
    backup = SKIP_BACKUP not in confirmation.casefold() and root is not None and root.is_dir()
    lines = [f"Vault: {root or 'none'}", f"Removes {len(selected.preview()['remove'])} items"]
    lines.append("An encrypted backup is made first" if backup else "No backup is made")
    if not env.confirm(TITLES[selected.scope], lines):
        return {
            "proceed": False,
            "status": "cancelled",
            "applied": False,
            "next_action": "Nothing was removed.",
        }
    if not backup:
        return {"proceed": True, "backup": None}
    assert root is not None
    destination = vault.default_backup(root)
    password = env.secret("backup-new", str(destination))
    if not password:
        return {
            "proceed": False,
            "status": "cancelled",
            "applied": False,
            "next_action": "No backup password was given, so nothing was removed.",
        }
    made = management.create_backup(root, destination, password, consent=consent)
    return {"proceed": True, "backup": made["backup"]}
