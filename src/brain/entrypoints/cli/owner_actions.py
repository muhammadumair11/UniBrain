"""Owner workflows for the owner's own terminal, a fallback when no AI client is available.

AI clients do the same through `manage_plan`/`manage_decide` and `maintenance plan`."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from brain.app.bus import dispatch
from brain.app.session import Session
from brain.interfaces import setup_wizard
from brain.interfaces.interaction import Owner
from brain.interfaces.owner_steps import ask_path, reset_flow, restore_backup, show_plan, vault_root
from brain.kernel.blocks import render
from brain.kernel.envelope import Envelope, response
from brain.onboarding import management, vault
from brain.onboarding.confirmations import confirm_onboarding
from brain.onboarding.setup import local


def _setup(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    return setup_wizard.run_setup({"path": None, "rebind": False, "obsidian": None, **args}, ui)


def _vault_select(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    path = args.get("path") or ask_path("Full path to the vault folder: ", ui)
    if name == "vault locate" and not (path / vault.MANIFEST).is_file():
        raise ValueError("That folder is not an existing UniBrain vault.")
    return setup_wizard.run_setup({"path": path, "rebind": True, "obsidian": None}, ui)


def _recover(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    return response(management.recover(consent=None))


def _settings_edit(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    from brain.agency import configuration, policy

    root = vault_root()
    names = list(configuration.SPECS)
    ui.tell("Choose preferences:\n" + "\n".join(f"{i + 1}. {key}" for i, key in enumerate(names)))
    selection = ui.ask("Preference group number: ").strip()
    if not selection.isdigit() or not 1 <= int(selection) <= len(names):
        raise ValueError("Choose one of the displayed groups.")
    group = names[int(selection) - 1]
    current = policy.settings(root, group)
    choices: dict[str, Any] = {}
    for key, (options, effect) in configuration.SPECS[group].items():
        ui.tell(f"{key}: {effect}\nCurrent: {current.get(key, 'not configured')}")
        ui.tell("\n".join(f"{i + 1}. {value}" for i, value in enumerate(options)))
        answer = ui.ask(f"Choose {key} by number: ").strip()
        if not answer.isdigit() or not 1 <= int(answer) <= len(options):
            raise ValueError("Choose one of the displayed options. Nothing was applied.")
        choices[key] = options[int(answer) - 1]
    reason = ui.ask("Reason for this change: ").strip()
    files = configuration.changes(root, {group: choices})
    from brain.history.changelog import apply_changes

    change = apply_changes(
        root,
        op="configuration",
        by="owner",
        files=files,
        details={"reason": reason, "approval_channel": "direct-user"},
        consent=None,
    )
    confirm_onboarding(root, files, consent=None)
    return response({"applied": True}, change_id=change.id)


def _record_removal(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    ref = args.get("ref") or ui.ask("Record title, ID or vault-relative path: ").strip()
    if name == "archive":
        if ui.ask(f"Archive {ref}? [y/N] ").strip().lower() not in {"y", "yes"}:
            return response({"cancelled": True})
        return dispatch(
            Session(vault_root(), "owner"),
            "update_field",
            {"ref": ref, "name": "status", "value": "archived"},
        )
    selected = management.record_plan(ref, forget=name == "forget record")
    if args.get("dry_run"):
        return response(selected.preview())
    show_plan(selected.preview(), ui)
    if ui.ask("Type DELETE to apply this exact removal: ") != "DELETE":
        return response({"cancelled": True})
    return response(management.execute(selected, consent=None))


def _backup_list(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    return response(
        {
            "backups": [{"path": p, "exists": Path(p).is_file()} for p in management.backups()],
            "notice": "Only backups registered by this installation are listed.",
        }
    )


def _backup_create(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    root = vault_root()
    destination = args.get("destination") or vault.default_backup(root)
    return response(
        management.create_backup(
            root,
            destination,
            ui.password("New backup password: ", confirm=True),
            consent=None,
        )
    )


def _backup_restore(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    return restore_backup(args, ui)


def _backup_delete(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    archive = (args.get("archive") or ask_path("Registered backup path: ", ui)).resolve()
    if str(archive) not in management.backups() or archive.is_symlink():
        raise ValueError("Select an existing registered backup, not a linked file.")
    if args.get("dry_run"):
        return response({"remove": [str(archive)], "keep": ["Vault and other backups"]})
    if ui.ask(f"Type {archive.name} to delete this backup: ") != archive.name:
        return response({"cancelled": True})
    archive.unlink()
    return response({"deleted": str(archive)})


def _vault_open(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    root = vault_root()
    from brain.onboarding.setup.env import Env

    Env.current().open_url("obsidian://open?" + urlencode({"path": str(root / "Home.md")}))
    return response({"launch_requested": True, "vault": str(root)})


def _setup_ai(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    from brain.interfaces.client_setup import configure_clients

    return configure_clients(vault_root(), ui, preview=args.get("preview", False))


def _handoff(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    setup_wizard.handoff(ui)
    return response({"next_action": "Copy the displayed prompt into your AI coding app."})


def _doctor(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    from brain.features.health.commands import doctor_report

    return doctor_report(local.bound_vault())


def _dashboard_open(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    import os
    import subprocess
    import sys

    if not management.state().get("ready"):
        raise ValueError("Complete onboarding before opening Atlas.")
    command = [sys.executable, "-m", "brain", "dashboard", "open"]
    if args.get("city"):
        command.append("--city")
    subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        start_new_session=os.name != "nt",
    )
    return response({"dashboard": "Launch requested"})


def _onboarding(name: str, args: dict[str, Any], ui: Owner) -> Envelope:
    return response(management.state())


_Handler = Callable[[str, dict[str, Any], Owner], Envelope]

# Owner workflows by exact command name. Reset scopes are matched separately in `run`.
_HANDLERS: dict[str, _Handler] = {
    "setup": _setup,
    "vault switch": _vault_select,
    "vault locate": _vault_select,
    "recover": _recover,
    "settings edit": _settings_edit,
    "archive": _record_removal,
    "delete": _record_removal,
    "forget record": _record_removal,
    "backup list": _backup_list,
    "backup create": _backup_create,
    "backup restore": _backup_restore,
    "restore_backup": _backup_restore,
    "backup delete": _backup_delete,
    "vault open": _vault_open,
    "setup_ai": _setup_ai,
    "handoff": _handoff,
    "doctor": _doctor,
    "dashboard open": _dashboard_open,
    "onboarding": _onboarding,
}


def run(name: str, args: dict[str, Any] | None = None, *, ui: Owner) -> Envelope:
    """Called only from the owner-terminal boundary, never from an AI session."""
    args = args or {}
    if (name == "reset" or name.startswith("reset ")) and args.get("dry_run"):
        scope = name.split(" ", 1)[1] if " " in name else "menu"
        return reset_flow(scope, ui=ui, dry_run=True)
    management.require_owner(consent=None)
    handler = _HANDLERS.get(name)
    if handler is not None:
        return handler(name, args, ui)
    if name == "reset" or name.startswith("reset ") or name in {"disconnect", "vault delete"}:
        scope = name.split(" ", 1)[1] if " " in name else "menu" if name == "reset" else name
        return reset_flow(scope, ui=ui, dry_run=args.get("dry_run", False))
    root = vault_root()
    result = dispatch(Session(root, "owner"), name, args)
    if name == "onboarding_finish" and result["ok"]:
        ui.tell("Onboarding is complete. You can now use UniBrain.")
    return result


def describe(result: Envelope) -> str:
    if not result["ok"]:
        return "\n".join(f"{e['message']}\n{e.get('fix') or ''}" for e in result["errors"])
    data = result["data"]
    if isinstance(data, dict):
        if data.get("cancelled"):
            return "Cancelled. No further changes were made."
        if data.get("completed"):
            return f"Completed: {data['completed']}.\n{data.get('next_action', '')}"
        if data.get("verified") and data.get("backup"):
            return f"Encrypted backup saved and verified:\n{data['backup']}"
        if data.get("restored"):
            return f"Backup restored to:\n{data['restored']}\n{data.get('next_action', '')}"
        if "recovered" in data:
            return str(data.get("message", "Recovery complete."))
        if "backups" in data:
            entries = data["backups"]
            listing = "\n".join(
                f"{entry['path']}" + (" (missing)" if not entry["exists"] else "")
                for entry in entries
            )
            return (listing or "No registered backups.") + "\n" + str(data.get("notice", ""))
    if isinstance(data, dict) and (text := render.proposal_text(data)):
        return text
    if isinstance(data, dict) and "stage" in data:
        return f"Status: {data['stage']}\n{data.get('next_action', '')}" + render.progress_lines(
            data
        )
    return json.dumps(data, indent=2, ensure_ascii=False)
