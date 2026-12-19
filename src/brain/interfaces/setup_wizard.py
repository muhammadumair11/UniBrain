"""The owner's setup wizard (``unibrain setup``): the AI path's steps, asked in a terminal.

A thin front end on the setup engine. The owner at their own terminal is the consent, so there is
no chat packet; moving to another vault and repairs need typed confirmations instead. The
password goes from the owner's keyboard to the engine, never anywhere else.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from brain.interfaces.interaction import ArgumentError, Owner
from brain.kernel.envelope import Envelope, response
from brain.onboarding import gate
from brain.onboarding import vault as lifecycle
from brain.onboarding.setup import apply, binding, discovery, guides, local, repair, vault_plan
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.steps.identity import OWNER_FILE
from brain.secrets import store as secret_store
from brain.skills import registry as skill_registry

MISSING_MENU = (
    "1. Create a vault at this location\n2. Locate or choose another folder\n"
    "3. Restore an encrypted backup\n4. Disconnect UniBrain\n0. Cancel"
)


def handoff(ui: Owner) -> None:
    ui.tell("\nLocal setup is complete. From this point onwards, use AI to continue onboarding.")
    ui.tell(f"Open this project in your AI coding app: {local.installation_root()}")
    ui.tell("\nCopy and send this prompt:\n")
    prompt = (
        "Continue my UniBrain onboarding. Read AGENTS.md, then run "
        "`uv run unibrain onboarding` and guide me through the remaining steps "
        "one question at a time. Use only my answers. Explain protected changes "
        "in plain words and ask for my decision in chat. "
        "Never ask for passwords in chat."
    )
    ui.tell(prompt)
    ui.show_handoff(prompt, str(local.installation_root()))


def folder(path: Path, env: Env) -> Path:
    """The engine's folder check on a path the owner typed (relative to here, ``~`` allowed)."""
    return vault_plan.check_folder(env, Path(os.path.abspath(path.expanduser())))


def open_vault(env: Env, root: Path, ui: Owner) -> None:
    # A courtesy at the end of setup: it launches the app and records nothing. The owner can
    # open the vault any time with `unibrain vault open`.
    ui.tell(f"Opening your vault in Obsidian: {root}", flush=True)
    env.open_url("obsidian://open?" + urlencode({"path": str(root / "Home.md")}))
    ui.tell("If Obsidian asks you to select a vault folder, choose the folder shown above.")


def _settings(env: Env, rebind: bool, ui: Owner) -> None:
    try:
        env.bound_vault()
    except (OSError, ValueError):
        if not rebind:
            raise ArgumentError(
                "Installation settings are damaged. Run setup --rebind locally."
            ) from None
        if ui.ask("Type REPAIR to back up and replace damaged installation settings: ") != "REPAIR":
            raise ArgumentError("Repair cancelled.") from None
        repair.settings(env)


def _obsidian(env: Env, args: dict[str, Any], ui: Owner) -> bool:
    if args["obsidian"]:
        discovery.remember_obsidian(env, args["obsidian"])
    if discovery.discover_obsidian(env):
        return True
    ui.tell("Obsidian could not be located automatically. If downloaded only, install it first.")
    selected = ui.ask("Installed Obsidian executable path (or Enter to stop): ").strip().strip('"')
    if not selected:
        return False
    discovery.remember_obsidian(env, Path(selected))
    return True


def _missing(current: Path, args: dict[str, Any], ui: Owner) -> Path | Envelope:
    """The bound vault is gone: create it again, choose another, restore or disconnect."""
    ui.tell(f"Your configured vault is missing or incomplete: {current}")
    ui.tell(MISSING_MENU)
    choice = ui.ask("Choose an option: ").strip()
    if choice == "1":
        return current
    if choice == "2":
        args["rebind"] = True
        return Path(ui.ask("Full vault folder path: ").strip().strip('"')).expanduser()
    if choice in {"3", "4"}:
        # Only this branch needs the maintenance steps, so CLI startup does not load them.
        from brain.interfaces import owner_steps
        from brain.onboarding import management

        management.require_owner(consent=None)
        if choice == "3":
            return owner_steps.restore_backup({}, ui)
        return owner_steps.reset_flow("disconnect", ui=ui)
    if choice in {"", "0"}:
        return response({"cancelled": True})
    raise ArgumentError("Choose one of the numbered options.")


def _initialize(target: Path, ui: Owner) -> None:
    """Create or adopt the vault with name and password asked first, so it is never half-made."""
    try:
        mode = vault_plan.mode_of(target)
    except ValueError as exc:
        raise ArgumentError(str(exc)) from None
    if mode == "connect":
        return
    if mode == "adopt":
        ui.tell("Existing Obsidian vault found. UniBrain will preserve your notes and settings.")
    owner = ui.ask("Owner name: ").strip()
    password = ui.password("New master password: ", confirm=True)
    make = lifecycle.adopt if mode == "adopt" else lifecycle.create
    make(target, lifecycle.TEMPLATE_ROOT, owner, password)
    ui.tell("Keep your master password safe; it cannot be recovered. Never paste it into chat.")


def _repair_onboarding(
    current: Path | None, target: Path | None, args: dict[str, Any], ui: Owner
) -> Path | None:
    """Offer to reset damaged setup decisions when rebinding; return the resulting target."""
    if (
        current is not None
        and current.is_dir()
        and args["rebind"]
        and repair.decisions_damaged(current)
    ):
        if ui.ask("Type REPAIR ONBOARDING to reset damaged setup decisions (answers remain): ") != (
            "REPAIR ONBOARDING"
        ):
            raise ArgumentError("Onboarding repair cancelled.") from None
        repair.decisions(current)
        target = target or current
    return target


def _confirm_rebind(current: Path | None, target: Path, args: dict[str, Any], ui: Owner) -> None:
    if current is not None and current != target:
        if not args["rebind"]:
            raise ArgumentError("One installation uses one vault. Use setup --rebind to move it.")
        if ui.ask(f"Type REBIND to replace the binding to {current}: ") != "REBIND":
            raise ArgumentError("Vault rebinding cancelled.")


def _ensure_owner(target: Path, ui: Owner) -> None:
    # A full reset removes the owner and master-key files as well as personal records.
    # Set those again privately before resuming the normal onboarding interview.
    if not (target / secret_store.CONFIG).is_file():
        owner = ui.ask("Owner name: ").strip()
        if not owner:
            raise ArgumentError("Enter the owner's name.")
        repair.reinitialize(target, owner, ui.password("New master password: ", confirm=True))
    elif not (target / OWNER_FILE).is_file():
        owner = ui.ask("Owner name: ").strip()
        if not owner:
            raise ArgumentError("Enter the owner's name.")
        try:
            apply.record_identity(target, owner)
        except ValueError as exc:
            raise ArgumentError(str(exc)) from None


def _ask_target(ui: Owner) -> Path:
    ui.tell("Obsidian is installed. Choose where your one UniBrain vault will live.")
    ui.tell("Choose a new folder, an empty folder, or an existing Obsidian vault.")
    return Path(ui.ask("Full vault folder path: ").strip())


def run_setup(args: dict[str, Any], ui: Owner) -> Envelope:
    env = Env.current()
    if env.settings.with_suffix(".pending.json").exists():
        return gate.rejection(gate.status(index=None))
    guides.provision(env)
    _settings(env, args["rebind"], ui)
    if not _obsidian(env, args, ui):
        return gate.rejection(gate.status(index=None))
    current, target = env.bound_vault(), args["path"]
    if current is not None and not (current / lifecycle.MANIFEST).is_file() and target is None:
        chosen = _missing(current, args, ui)
        if not isinstance(chosen, Path):
            return chosen
        target = chosen
    target = _repair_onboarding(current, target, args, ui)
    if target is None and current is not None and not args["rebind"]:
        progress = gate.status(current, index=None)
        # Both stages mean the vault still needs the owner here: a name, or a password.
        if progress["stage"] not in {"identity", "password"}:
            if progress["stage"] == "onboarding":
                handoff(ui)
            return response(progress)
        target = current
    if target is None:
        target = _ask_target(ui)
    target = folder(target, env)
    _confirm_rebind(current, target, args, ui)
    _initialize(target, ui)
    _ensure_owner(target, ui)
    binding.bind(env, target, replace=args["rebind"])
    skill_registry.sync(target)
    open_vault(env, target, ui)
    progress = gate.status(target, index=None)
    if progress["stage"] == "onboarding":
        handoff(ui)
    return response(progress)
