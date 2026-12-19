"""Every owner operation by name, and the read-only status."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from brain.onboarding import gate, management, vault
from brain.onboarding.setup import repair
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.manage import secrets
from brain.onboarding.setup.manage import vault as vault_ops
from brain.onboarding.setup.manage.backups import (
    apply_backup_create,
    apply_backup_delete,
    apply_backup_restore,
    plan_backup_create,
    plan_backup_delete,
    plan_backup_restore,
)

Planner = Callable[[Env, dict[str, Any]], Any]


Applier = Callable[[Env, Any], dict[str, Any]]


OPERATIONS: dict[str, tuple[Planner, Applier]] = {
    "backup-create": (plan_backup_create, apply_backup_create),
    "backup-restore": (plan_backup_restore, apply_backup_restore),
    "backup-delete": (plan_backup_delete, apply_backup_delete),
    "vault-move": (vault_ops.plan_vault_move, vault_ops.apply_vault_move),
    "recover": (vault_ops.plan_recover, vault_ops.apply_recover),
    "repair-settings": (vault_ops.plan_repair_settings, vault_ops.apply_repair),
    "repair-decisions": (vault_ops.plan_repair_decisions, vault_ops.apply_repair),
    "credential-add": (secrets.plan_credential_add, secrets.apply_credential),
    "credential-rotate": (secrets.plan_credential_rotate, secrets.apply_credential),
}


def _next(env: Env, bound: Path | None) -> str | None:
    """The owner operation that fixes the current state, if any."""
    if management.journal_path().exists():
        return "An operation was interrupted: run `unibrain manage_plan recover`."
    if bound is None:
        return "No vault is connected: run `unibrain setup_status`, or `unibrain manage_plan "
        "vault-move --folder PATH` for an existing vault."
    if not (bound / vault.MANIFEST).is_file():
        return (
            f"The vault at {bound} is missing: `unibrain manage_plan vault-move --folder PATH` "
            "if it moved, `manage_plan backup-restore` to restore it, or `setup_status` for a "
            "new one."
        )
    if repair.decisions_damaged(bound):
        return "The onboarding decisions are damaged: run `unibrain manage_plan repair-decisions`."
    return None


def status(env: Env) -> dict[str, Any]:
    """Where management stands, read only: the vault, backups and what to fix first."""
    try:
        bound = env.bound_vault()
    except ValueError as exc:
        return {
            "vault": None,
            "problem": str(exc),
            "next_action": "The installation settings are damaged: run "
            "`unibrain manage_plan repair-settings`.",
            "operations": sorted(OPERATIONS),
        }
    usable = bool(bound and (bound / vault.MANIFEST).is_file())
    state = gate.status(bound, index=None, env=env) if usable else {}
    return {
        "vault": str(bound) if bound else None,
        "vault_present": usable,
        "stage": state.get("stage"),
        **{k: state[k] for k in ("cause", "code", "files", "problems") if k in state},
        "next_action": state.get("next_action")
        if state.get("cause")
        else _next(env, bound) or state.get("next_action"),
        "pending_recovery": management.journal_path().exists(),
        "backups": [{"path": p, "exists": Path(p).is_file()} for p in management.backups()],
        "operations": sorted(OPERATIONS),
    }
