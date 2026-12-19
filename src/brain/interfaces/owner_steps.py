"""Interactive owner steps shared by the setup wizard and the management actions.

Asking for a folder, showing a removal plan, resetting and restoring a backup. Callers check
that the owner is at the terminal (``management.require_owner``) before running a step.
"""

from pathlib import Path
from typing import Any

from brain.interfaces.interaction import Owner
from brain.kernel.blocks import render
from brain.kernel.envelope import Envelope, response
from brain.onboarding import management, vault
from brain.onboarding.setup import local


def ask_path(label: str, ui: Owner) -> Path:
    value = ui.ask(label).strip().strip('"')
    if not value:
        raise ValueError("No folder was selected. Nothing was changed.")
    return Path(value).expanduser().resolve()


def vault_root() -> Path:
    root = local.bound_vault()
    if root is None or not (root / vault.MANIFEST).is_file():
        raise ValueError(
            "Your configured vault is missing. Use Setup to locate, restore or recreate it."
        )
    return root


def show_plan(preview: dict[str, Any], ui: Owner) -> None:
    reviewed = ui.review_plan(preview)
    if reviewed is not None:
        if not reviewed:
            raise ValueError("Cancelled. Nothing was removed.")
        return
    for line in render.plan_lines(preview):
        ui.tell(line)


def reset_flow(scope: str, *, ui: Owner, dry_run: bool = False) -> Envelope:
    if scope == "menu":
        if dry_run:
            scope = "vault"  # Preserve the original reset --dry-run contract.
        else:
            ui.tell(
                "What would you like to do?\n"
                "1. Clear content; keep my setup\n2. Start this vault over\n"
                "3. Reset settings\n4. Restart onboarding\n5. Clear search caches\n"
                "6. Reset everything for this installation\n"
                "7. Disconnect; keep my vault\n8. Delete the vault folder\n0. Cancel"
            )
            choices = dict(
                zip("12345678", (*management.SCOPES[:6], "disconnect", "delete"), strict=True)
            )
            chosen = ui.ask("Choose an option: ").strip()
            if chosen in {"", "0"}:
                return response({"cancelled": True})
            if chosen not in choices:
                raise ValueError("Choose one of the numbered options.")
            scope = choices[chosen]
    selected = management.plan(scope)
    if dry_run:
        return response(selected.preview())
    show_plan(selected.preview(), ui)
    if selected.root and selected.root.is_dir() and scope not in {"cache", "disconnect"}:
        answer = ui.ask("Make an encrypted backup outside this vault first? [Y/n] ").strip().lower()
        if answer not in {"", "y", "yes", "n", "no"}:
            raise ValueError("Answer Y or N. Nothing was changed.")
        if answer not in {"n", "no"}:
            destination = vault.default_backup(selected.root)
            management.create_backup(
                selected.root,
                destination,
                ui.password("Backup password: ", confirm=True),
                consent=None,
            )
            ui.tell(f"Verified encrypted backup saved to: {destination}")
    confirmation = selected.root.name if selected.root else "RESET"
    if ui.ask(f"Type {confirmation} to confirm {scope}: ") != confirmation:
        return response({"cancelled": True})
    result = management.execute(selected, consent=None)
    return response(result)


def restore_backup(args: dict[str, Any], ui: Owner) -> Envelope:
    """Restore an encrypted backup into a new folder; locating it is a separate step."""
    archive = args.get("archive") or ask_path("Full path to encrypted backup: ", ui)
    destination = args.get("destination") or ask_path("New folder for restored vault: ", ui)
    destination = local.validate_location(destination)
    vault.restore_backup(archive, destination, ui.password("Backup password: "))
    return response(
        {
            "restored": str(destination),
            "next_action": "Connect the restored folder with `uv run unibrain setup --rebind` "
            "here, or ask your AI client to run `manage_plan vault-move`.",
        }
    )
