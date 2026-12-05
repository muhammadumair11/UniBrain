"""Owner workflows shared by the CLI and Textual, with injectable interactions."""

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from brain.interfaces import interaction as ui
from brain.interfaces.commands import Session
from brain.interfaces.dispatch import dispatch
from brain.interfaces.response import Envelope, response
from brain.onboarding import installation, management, vault


def _path(label: str) -> Path:
    value = ui.ask(label).strip().strip('"')
    if not value:
        raise ValueError("No folder was selected. Nothing was changed.")
    return Path(value).expanduser().resolve()


def _root() -> Path:
    root = installation.bound_vault()
    if root is None or not (root / vault.MANIFEST).is_file():
        raise ValueError(
            "Your configured vault is missing. Use Setup to locate, restore or recreate it."
        )
    return root


def show_plan(preview: dict[str, Any]) -> None:
    reviewed = ui.review_plan(preview)
    if reviewed is not None:
        if not reviewed:
            raise ValueError("Cancelled. Nothing was removed.")
        return
    ui.tell(
        f"Operation: {preview['operation']}\nVault: {preview.get('vault') or 'None configured'}"
    )
    for key in ("remove", "replace", "keep"):
        ui.tell(f"\n{key.capitalize()}:")
        for item in preview.get(key, []):
            ui.tell(f"  {item}")
    ui.tell(preview.get("notice", ""))


def reset_flow(scope: str, *, dry_run: bool = False) -> Envelope:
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
    show_plan(selected.preview())
    if selected.root and selected.root.is_dir() and scope not in {"cache", "disconnect"}:
        answer = ui.ask("Make an encrypted backup outside this vault first? [Y/n] ").strip().lower()
        if answer not in {"", "y", "yes", "n", "no"}:
            raise ValueError("Answer Y or N. Nothing was changed.")
        if answer not in {"n", "no"}:
            destination = vault.default_backup(selected.root)
            management.create_backup(
                selected.root, destination, ui.password("Backup password: ", confirm=True)
            )
            ui.tell(f"Verified encrypted backup saved to: {destination}")
    confirmation = selected.root.name if selected.root else "RESET"
    if ui.ask(f"Type {confirmation} to confirm {scope}: ") != confirmation:
        return response({"cancelled": True})
    result = management.execute(selected)
    return response(result)


def run(name: str, args: dict[str, Any] | None = None) -> Envelope:
    """Called only from the owner-terminal boundary, never from an AI session."""
    args = args or {}
    if (name == "reset" or name.startswith("reset ")) and args.get("dry_run"):
        scope = name.split(" ", 1)[1] if " " in name else "menu"
        return reset_flow(scope, dry_run=True)
    management.require_owner()
    from brain.interfaces import cli

    if name == "setup":
        return cli._setup({"path": None, "rebind": False, "obsidian": None, **args})
    if name in {"vault switch", "vault locate"}:
        path = args.get("path") or _path("Full path to the vault folder: ")
        if name == "vault locate" and not (path / vault.MANIFEST).is_file():
            raise ValueError("That folder is not an existing UniBrain vault.")
        return cli._setup({"path": path, "rebind": True, "obsidian": None})
    if name == "recover":
        return response(management.recover())
    if name == "settings edit":
        from brain.agency import configuration, policy

        root = _root()
        names = list(configuration.SPECS)
        ui.tell(
            "Choose preferences:\n" + "\n".join(f"{i + 1}. {key}" for i, key in enumerate(names))
        )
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
        )
        configuration.confirm_onboarding(root, files)
        return response({"applied": True}, change_id=change.id)

    if name in {"archive", "delete", "forget record"}:
        ref = args.get("ref") or ui.ask("Record title, ID or vault-relative path: ").strip()
        if name == "archive":
            if ui.ask(f"Archive {ref}? [y/N] ").strip().lower() not in {"y", "yes"}:
                return response({"cancelled": True})
            return dispatch(
                Session(_root(), "owner"),
                "update_field",
                {"ref": ref, "name": "status", "value": "archived"},
            )
        selected = management.record_plan(ref, forget=name == "forget record")
        if args.get("dry_run"):
            return response(selected.preview())
        show_plan(selected.preview())
        if ui.ask("Type DELETE to apply this exact removal: ") != "DELETE":
            return response({"cancelled": True})
        return response(management.execute(selected))
    if name == "reset" or name.startswith("reset ") or name in {"disconnect", "vault delete"}:
        scope = name.split(" ", 1)[1] if " " in name else "menu" if name == "reset" else name
        return reset_flow(scope, dry_run=args.get("dry_run", False))
    if name == "backup list":
        return response(
            {
                "backups": [{"path": p, "exists": Path(p).is_file()} for p in management.backups()],
                "notice": "Only backups registered by this installation are listed.",
            }
        )
    if name == "backup create":
        root = _root()
        destination = args.get("destination") or vault.default_backup(root)
        return response(
            management.create_backup(
                root, destination, ui.password("New backup password: ", confirm=True)
            )
        )
    if name in {"backup restore", "restore_backup"}:
        archive = args.get("archive") or _path("Full path to encrypted backup: ")
        destination = args.get("destination") or _path("New folder for restored vault: ")
        destination = installation.validate_location(destination)
        vault.restore_backup(archive, destination, ui.password("Backup password: "))
        return response(
            {
                "restored": str(destination),
                "next_action": "Use Locate vault to connect the restored folder.",
            }
        )
    if name == "backup delete":
        archive = (args.get("archive") or _path("Registered backup path: ")).resolve()
        if str(archive) not in management.backups() or archive.is_symlink():
            raise ValueError("Select an existing registered backup, not a linked file.")
        if args.get("dry_run"):
            return response({"remove": [str(archive)], "keep": ["Vault and other backups"]})
        if ui.ask(f"Type {archive.name} to delete this backup: ") != archive.name:
            return response({"cancelled": True})
        archive.unlink()
        return response({"deleted": str(archive)})
    if name == "vault open":
        root = _root()
        cli._open_obsidian_url("obsidian://open?" + urlencode({"path": str(root / "Home.md")}))
        return response({"launch_requested": True, "vault": str(root)})
    if name == "setup_ai":
        return cli._setup_ai(_root(), preview=args.get("preview", False))
    if name == "handoff":
        cli._setup_ai_handoff()
        return response({"next_action": "Copy the displayed prompt into your AI coding app."})
    if name == "doctor":
        from brain.interfaces.commands import doctor_report

        return doctor_report(installation.bound_vault())
    if name == "dashboard open":
        import os
        import subprocess
        import sys

        if not management.state().get("ready"):
            raise ValueError("Complete onboarding before opening Atlas.")
        subprocess.Popen(
            [sys.executable, "-m", "brain", "dashboard", "open"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            start_new_session=os.name != "nt",
        )
        return response({"dashboard": "Launch requested"})
    if name == "onboarding":
        return response(management.state())
    root = _root()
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
    if isinstance(data, dict) and isinstance(data.get("review"), dict):
        table = data["review"].get("table_markdown")
        if table:
            return (
                f"Proposal: {data.get('proposal_id', '')}\n{table}\n"
                "Open the browser approval center to review and apply this proposal."
            )
    if isinstance(data, dict) and "stage" in data:
        return f"Status: {data['stage']}\n{data.get('next_action', '')}"
    return json.dumps(data, indent=2, ensure_ascii=False)
