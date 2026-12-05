"""The Uni-Brain command-line entry point."""

import importlib.util
import json
import os
import re
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Any
from uuid import uuid4

from brain import env_value, telemetry
from brain.core import fileio
from brain.core.record import RecordError, from_input
from brain.interfaces.cli_parser import ArgumentError, Parser
from brain.interfaces.cli_parser import input_record as _input_record
from brain.interfaces.command_registry import LOCAL_COMMANDS
from brain.interfaces.commands import COMMANDS, Session, doctor_report
from brain.interfaces.dispatch import CONFIDENTIAL_READS, dispatch
from brain.interfaces.interaction import ask as input
from brain.interfaces.interaction import password as prompt_password
from brain.interfaces.interaction import tell as print
from brain.interfaces.response import DEFAULT_BYTES, Envelope, encode, failure, message, response
from brain.onboarding import clients, gate, installation
from brain.onboarding import vault as lifecycle
from brain.read.visibility import Access
from brain.secrets import store as secret_store
from brain.secrets import terminal
from brain.skills import registry as skill_registry

CLIENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
# Commands that change the vault's setup and read confirmations from standard input.
MEANING = "_brain/meaning.yaml"
PRIVATE_INPUT_COMMANDS = frozenset({"setup", "create", "setup_ai", "restore_backup", "manage"})


def needs_owner_terminal(name: str, args: dict[str, Any]) -> bool:
    """Compatibility name: only private credential/interactive UI input needs a terminal."""
    command = COMMANDS.get(name)
    return name in PRIVATE_INPUT_COMMANDS or bool(command and command.private_input)


def _parser() -> Parser:
    return Parser()


def _print(result: Envelope, *, compact: bool = False) -> int:
    pretty = None if compact else json.dumps(result, ensure_ascii=True, indent=2, allow_nan=False)
    print(pretty if pretty and len(pretty) <= DEFAULT_BYTES else encode(result))
    return 0 if result["ok"] else 1


def _create(root: Path | None, args: dict[str, Any]) -> Envelope:
    if root is None:
        name = input("Vault name: ").strip()
        if (
            not name
            or name in {".", ".."}
            or any(char in name for char in '/\\:*?"<>|')
            or name.endswith(".")
        ):
            raise ArgumentError("Choose a simple vault name.")
        location = input("Parent folder: ").strip() or "."
        root = (Path(location).expanduser() / name).resolve()
    root = installation.validate_location(root)
    existing = installation.bound_vault()
    if existing is not None and existing != root:
        raise ArgumentError("This installation already has a vault. Use setup --rebind locally.")
    if not installation.obsidian():
        return gate.rejection(gate.status())
    owner = input("Owner name: ").strip()
    password = prompt_password("New master password: ", confirm=True)
    lifecycle.create(root, args["template"], owner, password)
    installation.bind(root)
    print("The master password is required to open encrypted data and cannot be recovered.")
    if (
        input("Save printable recovery instructions beside the vault? [y/N] ").strip().lower()
        == "y"
    ):
        file = root.with_name(root.name + "-recovery.txt")
        text = (
            f"Uni-Brain vault: {root}\nKeep a separate copy of the vault and its master password.\n"
            "Enter the saved password locally when unlocking the vault.\n"
            "Password storage location (fill this in and keep it safe): __________________\n"
        )
        try:
            fileio.write_new(file.parent, file.name, text)
        except FileExistsError:
            print(f"Recovery instructions already exist at {file}.")
    if importlib.util.find_spec("fastembed") and fileio.read_text(root, MEANING) is None:
        fileio.write_new(
            root, MEANING, "model: sentence-transformers/all-MiniLM-L6-v2\n"
        )  # English-only default
    if args["setup_ai"]:
        print(encode(_setup_ai(root)))
    if args["open"]:
        from urllib.parse import urlencode

        print(f"In Obsidian, use Open folder as vault for {root} if it has not been added yet.")
        _open_obsidian_url("obsidian://open?" + urlencode({"path": str(root / "Home.md")}))
    return response({"vault": str(root), "onboarding": gate.status(root)})


def _open_obsidian_url(url: str) -> None:
    """Keep terminal input independent of the external app and OS shell handler."""

    def launch() -> None:
        try:
            if sys.platform == "win32":
                os.startfile(url)
            else:
                webbrowser.open(url)
        except (OSError, webbrowser.Error):
            print("Could not launch Obsidian automatically. Open your vault folder in Obsidian.")
            return

    threading.Thread(target=launch, name="unibrain-open-obsidian", daemon=True).start()


def _setup_ai_handoff() -> None:
    print("\nLocal setup is complete. From this point onwards, use AI to continue onboarding.")
    print(f"Open this project in your AI coding app: {installation.installation_root()}")
    print("\nCopy and send this prompt:\n")
    prompt = (
        "Continue my UniBrain onboarding. Read AGENTS.md, then run "
        "`uv run unibrain onboarding` and guide me through the remaining steps "
        "one question at a time. Use only my answers. Tell me when I need to "
        "review protected changes in the local browser approval center. "
        "Never ask for passwords in chat."
    )
    print(prompt)
    from brain.interfaces.interaction import show_handoff

    show_handoff(prompt, str(installation.installation_root()))


def _setup(args: dict[str, Any]) -> Envelope:
    if installation.config_path().with_suffix(".pending.json").exists():
        return gate.rejection(gate.status())
    installation.provision_discovery()
    try:
        installation.load()
        installation.bound_vault()
    except (OSError, ValueError):
        if not args["rebind"]:
            raise ArgumentError(
                "Installation settings are damaged. Run setup --rebind locally."
            ) from None
        if input("Type REPAIR to back up and replace damaged installation settings: ") != "REPAIR":
            raise ArgumentError("Repair cancelled.") from None
        path = installation.config_path()
        raw = path.read_text(encoding="utf-8")
        fileio.write_new(path.parent, f"{path.name}.unibrain-backup-{uuid4().hex}", raw)
        fileio.replace(path.parent, path.name, '{"version": 1}\n')
    if args["obsidian"]:
        installation.set_obsidian(args["obsidian"])
    if not installation.discover_obsidian():
        print("Obsidian could not be located automatically. If downloaded only, install it first.")
        selected = (
            input("Installed Obsidian executable path (or Enter to stop): ").strip().strip('"')
        )
        if not selected:
            return gate.rejection(gate.status())
        installation.set_obsidian(Path(selected))
    current = installation.bound_vault()
    target = args["path"]
    if current is not None and not (current / lifecycle.MANIFEST).is_file() and target is None:
        print(f"Your configured vault is missing or incomplete: {current}")
        print(
            "1. Create a vault at this location\n2. Locate or choose another folder\n"
            "3. Restore an encrypted backup\n4. Disconnect UniBrain\n0. Cancel"
        )
        choice = input("Choose an option: ").strip()
        if choice == "1":
            target = current
        elif choice == "2":
            target = Path(input("Full vault folder path: ").strip().strip('"')).expanduser()
            args["rebind"] = True
        elif choice == "3":
            from brain.interfaces.management_actions import run

            return run("backup restore")
        elif choice == "4":
            from brain.interfaces.management_actions import run

            return run("disconnect")
        elif choice in {"", "0"}:
            return response({"cancelled": True})
        else:
            raise ArgumentError("Choose one of the numbered options.")
    if current is not None and current.is_dir() and args["rebind"]:
        try:
            gate.decisions(current)
        except (ValueError, TypeError):
            if input(
                "Type REPAIR ONBOARDING to reset damaged setup decisions (answers remain): "
            ) != ("REPAIR ONBOARDING"):
                raise ArgumentError("Onboarding repair cancelled.") from None
            from brain.history.changelog import FileChange, apply_changes

            previous = fileio.read_text(current, gate.DECISIONS)
            apply_changes(
                current,
                op="onboarding_repair",
                by="owner",
                files=[FileChange(gate.DECISIONS, previous, "{}\n")],
            )
            target = target or current
    if target is None and current is not None and not args["rebind"]:
        progress = gate.status(current)
        if progress["stage"] != "open-vault":
            if progress["stage"] == "onboarding":
                _setup_ai_handoff()
            return response(progress)
        target = current
    if target is None:
        print("Obsidian is installed. Choose where your one UniBrain vault will live.")
        print("Choose a new folder, an empty folder, or an existing Obsidian vault.")
        target = Path(input("Full vault folder path: ").strip()).expanduser().resolve()
    target = installation.validate_location(target)
    if current is not None and current != target:
        if not args["rebind"]:
            raise ArgumentError("One installation uses one vault. Use setup --rebind to move it.")
        if input(f"Type REBIND to replace the binding to {current}: ") != "REBIND":
            raise ArgumentError("Vault rebinding cancelled.")
    if not (target / lifecycle.MANIFEST).is_file():
        adopt = target.is_dir() and any(target.iterdir())
        if target.exists() and (
            not target.is_dir() or (adopt and not (target / ".obsidian").is_dir())
        ):
            raise ArgumentError("Choose a new or empty folder, or an existing Obsidian vault.")
        if adopt:
            print("Existing Obsidian vault found. UniBrain will preserve your notes and settings.")
        owner = input("Owner name: ").strip()
        password = prompt_password("New master password: ", confirm=True)
        initialize = lifecycle.adopt if adopt else lifecycle.create
        initialize(target, lifecycle.TEMPLATE_ROOT, owner, password)
        print("Keep your master password safe; it cannot be recovered. Never paste it into chat.")
    # A full reset removes the owner and master-key files as well as personal records.
    # Reinitialize those privately before resuming the normal onboarding interview.
    if not (target / secret_store.CONFIG).is_file():
        owner = input("Owner name: ").strip()
        if not owner:
            raise ArgumentError("Enter the owner's name.")
        password = prompt_password("New master password: ", confirm=True)
        secret_store.initialize(target, password)
        previous = fileio.read_text(target, "_brain/owner.json")
        content = json.dumps({"name": owner}) + "\n"
        if previous is None:
            fileio.write_new(target, "_brain/owner.json", content)
        else:
            fileio.replace(target, "_brain/owner.json", content)
    installation.bind(target, replace=args["rebind"])
    skill_registry.sync(target)
    from urllib.parse import urlencode

    if gate.decisions(target).get("opened") not in {"confirmed", "launched"}:
        print(f"Opening your vault in Obsidian: {target}", flush=True)
        _open_obsidian_url("obsidian://open?" + urlencode({"path": str(target / "Home.md")}))
        # Record the launch request without claiming the owner confirmed it.
        gate.save_decision(target, "opened", "launched")
        print("If Obsidian asks you to select a vault folder, choose the folder shown above.")
    progress = gate.status(target)
    if progress["stage"] == "onboarding":
        _setup_ai_handoff()
    return response(progress)


def _setup_ai(root: Path, *, preview: bool = False) -> Envelope:
    def approve(path: Path, patch: str) -> bool:
        print(f"Configuration: {path}\n{patch}")
        if preview:
            return False
        return input("Apply this configuration? [y/N] ").strip().lower() in {"y", "yes"}

    changed = {}
    warnings = []
    for name, path in clients.detected().items():
        try:
            changed[name] = clients.update(path, root, name, ask=approve)
        except (OSError, ValueError) as exc:
            changed[name] = "failed"
            warnings.append(
                message("client-config", f"{name}: {exc}", "Check the config and rerun setup_ai.")
            )
    skills = {} if preview else skill_registry.sync(root)
    try:
        changed["ask-before-send"] = ", ".join(
            f"{name} {state}"
            for name, state in clients.update_permissions(root, ask=approve).items()
        )
    except (OSError, ValueError) as exc:
        warnings.append(
            message("client-permissions", str(exc), "Edit the file and rerun setup_ai.")
        )
    return response(
        {
            "clients": changed,
            "preview": preview,
            "skills": {folder: len(names) for folder, names in skills.items()},
            "manual_stdio": clients.command(root, "custom-client"),
        },
        warnings=warnings,
    )


def _unlocked_command(root: Path, argv: list[str], max_bytes: int | None) -> Envelope:
    nested = vars(_parser().parse_args(argv[1:] if argv[:1] == ["--"] else argv))
    if nested.pop("vault") or nested.pop("client") or nested.pop("acting_role"):
        raise ArgumentError("Set up the vault before entering private credentials.")
    nested.pop("json")
    name = nested.pop("_command")
    if name not in CONFIDENTIAL_READS | {"write", "view export"}:
        raise ArgumentError("Supply a read command or an encrypted write after unlock.")
    if max_bytes is not None:
        nested.setdefault("max_bytes", max_bytes)
    key = secret_store.authenticate(root, prompt_password("Master password: "))
    if name == "write":
        nested["content"] = _input_record(nested["content"])
        # Validate the encryption opt-in before the write handler can persist any input.
        try:
            encrypted = from_input(nested["content"]).fields.get("encrypted") is True
        except RecordError:
            encrypted = False
        if not encrypted:
            raise ArgumentError("An unlocked write requires encrypted: true in the note.")
    return dispatch(
        Session(root, "owner", access=Access(confidential=True, note_key=key)), name, nested
    )


def main(argv: list[str] | None = None) -> int:
    telemetry.safe_configure()
    try:
        args = vars(_parser().parse_args(argv))
        name = args.pop("_command")
        compact = args.pop("json")
        explicit = args.pop("vault") or env_value("VAULT")
        try:
            root = None if name in {"setup", "manage", "recover"} else installation.bound_vault()
        except (OSError, ValueError):
            if name not in {"mcp", "onboarding", "doctor"}:
                raise ArgumentError(
                    "Installation settings need repair. Run setup --rebind."
                ) from None
            root = None
        if (
            name != "setup"
            and explicit
            and (root is None or Path(explicit).expanduser().resolve() != root)
        ):
            raise ArgumentError(
                "Vault paths no longer select a vault. Run unibrain setup PATH "
                "locally to configure this installation's one vault."
            )
        client = args.pop("client")
        shell_client = client or ("local-shell" if not terminal.interactive() else None)
        role = args.pop("acting_role")
        if role and (not client or name in {"mcp", "unlock"}):
            raise ArgumentError("Use --acting-role with --client for a single CLI command.")
        if name in LOCAL_COMMANDS and LOCAL_COMMANDS[name].private_input and client is not None:
            raise ArgumentError(
                "This interface needs private credential input; keep passwords out of chat."
            )
        if client is None and needs_owner_terminal(name, args) and not terminal.interactive():
            return _print(
                failure(
                    "private-input",
                    "Private credential entry requires an interactive interface. "
                    "Keep passwords out of chat; all approval decisions happen in chat.",
                    "Open a terminal window yourself and run the command there.",
                ),
                compact=compact,
            )
        if name == "manage":
            from brain.interfaces.management_app import ManagementApp

            ManagementApp().run()
            return 0
        if shell_client is not None and (
            name == "reset" or name.startswith("reset ") or name in {"disconnect", "vault delete"}
        ):
            if root is None:
                raise ArgumentError("Set up a vault before preparing maintenance.")
            scope = (
                name.removeprefix("reset ")
                if name.startswith("reset ")
                else "disconnect"
                if name == "disconnect"
                else "delete"
                if name == "vault delete"
                else "vault"
            )
            if args.get("dry_run"):
                from brain.onboarding.management import plan

                return _print(response(plan(scope).preview()), compact=compact)
            return _print(
                dispatch(
                    Session(Path(root), f"ai:{shell_client}"), "maintenance plan", {"scope": scope}
                ),
                compact=compact,
            )
        if shell_client is not None and name in {"delete", "forget record", "archive"}:
            if root is None:
                raise ArgumentError("Set up a vault before changing records.")
            session = Session(root, f"ai:{shell_client}")
            command = "update_field" if name == "archive" else "maintenance record"
            if name != "archive" and args.get("dry_run"):
                from brain.onboarding.management import record_plan

                return _print(
                    response(record_plan(args["ref"], forget=name == "forget record").preview()),
                    compact=compact,
                )
            arguments = (
                {"ref": args["ref"], "name": "status", "value": "archived"}
                if name == "archive"
                else {"ref": args["ref"], "forget": name == "forget record"}
            )
            return _print(dispatch(session, command, arguments), compact=compact)
        if name in LOCAL_COMMANDS and (
            name.startswith(("reset", "vault ", "backup "))
            or name
            in {
                "disconnect",
                "service stop",
                "recover",
                "archive",
                "delete",
                "forget record",
                "settings edit",
            }
        ):
            from brain.interfaces.management_actions import describe, run

            result = run(name, args)
            if compact or args.get("dry_run"):
                return _print(result, compact=compact)
            print(describe(result))
            return 0 if result["ok"] else 1
        if name == "build_zip":
            return _print(
                response(
                    {
                        "files": lifecycle.build_zip(args["repository"], args["output"]),
                        "path": str(args["output"].resolve()),
                    }
                ),
                compact=compact,
            )
        if name == "doctor":
            target = Path(root).expanduser().resolve() if root else None
            return _print(doctor_report(target), compact=compact)
        if name == "setup":
            result = _setup(args)
            if (
                not compact
                and result["ok"]
                and result["data"]
                and result["data"].get("stage") == "onboarding"
            ):
                return 0
            if not compact and result["ok"]:
                from brain.interfaces.management_actions import describe

                print(describe(result))
                return 0
            return _print(result, compact=compact)
        if name == "onboarding":
            try:
                return _print(response(gate.status(root)), compact=compact)
            except (OSError, ValueError, KeyError, TypeError):
                return _print(
                    gate.rejection(
                        {
                            "stage": "repair",
                            "ready": False,
                            "next_action": "Run unibrain setup --rebind locally to repair "
                            "settings.",
                        }
                    ),
                    compact=compact,
                )
        if name == "create":
            if root is not None:
                return _print(response(gate.status(root)), compact=compact)
            target = Path(root).expanduser().resolve() if root else None
            return _print(_create(target, args), compact=compact)
        if name == "restore_backup":
            target = installation.validate_location(args["destination"])
            lifecycle.restore_backup(args["archive"], target, prompt_password("Backup password: "))
            return _print(
                response(
                    {
                        "restored": str(target),
                        "next_action": "Run unibrain setup PATH --rebind to use the "
                        "restored folder.",
                    }
                ),
                compact=compact,
            )
        if name == "mcp" and (root is None or not root.is_dir()):
            root = installation.installation_root()
        if not root or not Path(root).is_dir():
            return _print(
                failure(
                    "setup-required",
                    "UniBrain requires Obsidian and an initialized vault.",
                    "Run unibrain setup in your own terminal. Then complete onboarding.",
                ),
                compact=compact,
            )
        root = Path(root).resolve()
        # MCP must stay connected while locked so tool calls can explain the next setup step.
        if name not in {"mcp", "setup_ai", "reset"} and (blocked := gate.check(root, name)):
            return _print(blocked, compact=compact)
        if name == "dashboard open":
            from brain.interfaces.dashboard_server import serve as serve_dashboard

            serve_dashboard(root, open_browser=not args["no_browser"])
            return 0
        if name == "atlas":
            from brain.interfaces.dashboard_page import export
            from brain.interfaces.registry import load_registry

            export(root, load_registry(root), args["output"])
            return _print(response({"path": str(args["output"].resolve())}), compact=compact)
        if name == "setup_ai":
            return _print(_setup_ai(root, preview=args["preview"]), compact=compact)
        if client is not None and not CLIENT_NAME.fullmatch(client):
            raise ArgumentError(
                "Use a client name containing letters, digits, dots, dashes or underscores."
            )
        if name == "mcp":
            if not client:
                raise ArgumentError("Supply a server-side --client name before mcp.")
            if "max_bytes" in args:
                raise ArgumentError("Set max_bytes in individual MCP tool calls.")
            try:
                from brain.interfaces.mcp_server import run_server
            except ImportError:
                return _print(
                    failure(
                        "missing-sdk",
                        "The MCP server dependencies are unavailable.",
                        "Install the project's mcp extra.",
                    ),
                    compact=compact,
                )
            run_server(root, client, **args)
            return 0
        if name == "unlock":
            if client:
                raise ArgumentError("Confidential unlock is available to the local owner.")
            return _print(
                _unlocked_command(root, args["local_command"], args.get("max_bytes")),
                compact=compact or "max_bytes" in args,
            )
        if name == "check" and args.pop("fix", None) == "ids":
            name = "fix_ids"
        if name in {"write", "onboarding_submit", "permissions plan"}:
            args["content"] = _input_record(args["content"])
        return _print(
            dispatch(
                Session(
                    root,
                    f"ai:{client}"
                    if client
                    else ("owner" if terminal.interactive() else "ai:local-shell"),
                    role=role.strip().casefold() if role else None,
                ),
                name,
                args,
            ),
            compact=compact or "max_bytes" in args,
        )
    except secret_store.SecretStoreError as exc:
        return _print(
            failure("secret-store", str(exc), "Check the vault and run unibrain secret --help.")
        )
    except (ArgumentError, OSError, ValueError, EOFError) as exc:
        return _print(
            failure("arguments", str(exc), "Run unibrain --help or check the input file.")
        )
