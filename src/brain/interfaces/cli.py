"""The Uni-Brain command-line entry point."""

import argparse
import importlib.util
import json
import os
import re
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Any, Literal, NoReturn, get_args, get_origin
from uuid import uuid4

from brain import __version__, env_value, telemetry
from brain.core import fileio
from brain.core.record import RecordError, from_input
from brain.interfaces.commands import COMMANDS, Command, Session, doctor_report
from brain.interfaces.dispatch import CONFIDENTIAL_READS, dispatch, parameters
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
LOCAL_OWNER = frozenset(
    {"setup", "create", "reset", "setup_ai", "restore_backup", "review_window", "approval_service"}
)


def needs_owner_terminal(name: str, args: dict[str, Any]) -> bool:
    """Whether a command may only run from the owner's own interactive terminal."""
    if name == "check" and args.get("fix") == "ids":
        name = "fix_ids"
    if name == "reset" and args.get("dry_run"):
        return False
    command = COMMANDS.get(name)
    return name in LOCAL_OWNER or (command is not None and command.owner_only)


class ArgumentError(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise ArgumentError(message)


def _examples(example: str) -> str:
    return f"Example: unibrain {example}"


def _parser() -> Parser:
    parser = Parser(
        prog="unibrain", description="Work with a Uni-Brain vault.", epilog=_examples("find garden")
    )
    parser.add_argument("--version", action="version", version=f"unibrain {__version__}")
    parser.add_argument("--vault", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--client", help="Run as an AI client with this configured name.")
    parser.add_argument("--acting-role", help="Select an AI role for a single CLI command.")
    parser.add_argument("--json", action="store_true", help="Write compact JSON.")
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=argparse.SUPPRESS,
        help="Maximum JSON response size in bytes.",
    )
    children = parser.add_subparsers(dest="_command", metavar="COMMAND")
    parser.set_defaults(_command="onboarding")
    groups: dict[str, Any] = {}
    for command in COMMANDS.values():
        group, separator, leaf = command.name.partition(" ")
        if separator:
            if group not in groups:
                branch = children.add_parser(
                    group, help=f"{group.capitalize()} commands.", epilog=_examples(command.example)
                )
                groups[group] = branch.add_subparsers(required=True, metavar="COMMAND")
            parent, label = groups[group], leaf
        else:
            parent, label = children, group
        sub = parent.add_parser(
            label,
            help=command.description,
            description=command.description,
            epilog=_examples(command.example),
        )
        sub.set_defaults(_command=command.name)
        _add_parameters(sub, command)
    mcp = children.add_parser(
        "mcp", help="Run the MCP server.", epilog=_examples("--client claude mcp")
    )
    mcp.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    mcp.add_argument("--host", help="Local Tailscale IP for HTTP.")
    mcp.add_argument("--port", type=int, default=8765)
    unlock = children.add_parser(
        "unlock",
        help="Read confidential notes or write a new encrypted note (owner).",
        epilog=_examples('unlock --confidential -- read "Garden" --depth full'),
    )
    unlock.add_argument("--confidential", action="store_true", required=True)
    unlock.add_argument("local_command", nargs=argparse.REMAINDER)
    create = children.add_parser("create", help="Create a new vault.")
    create.add_argument("--template", type=Path, default=lifecycle.TEMPLATE_ROOT)
    create.add_argument("--open", action="store_true")
    create.add_argument("--setup-ai", action="store_true")
    setup = children.add_parser(
        "setup", help="Verify Obsidian and configure this installation's vault."
    )
    setup.add_argument("path", type=Path, nargs="?", help="New or existing vault folder.")
    setup.add_argument(
        "--rebind", action="store_true", help="Explicitly replace the vault binding."
    )
    setup.add_argument(
        "--obsidian", type=Path, help="Installed Obsidian executable (portable installs)."
    )
    reset = children.add_parser("reset", help="Reset a vault from its manifest.")
    reset.add_argument("--template", type=Path, default=lifecycle.TEMPLATE_ROOT)
    reset.add_argument("--dry-run", action="store_true")
    setup_ai = children.add_parser("setup_ai", help="Preview and configure local AI clients.")
    setup_ai.add_argument(
        "--preview", action="store_true", help="Show proposed settings without saving."
    )
    children.add_parser(
        "review_window", help="Open a local page to approve or reject proposals (owner)."
    )
    approval_service = children.add_parser(
        "approval_service", help="Start the local browser approval service (owner)."
    )
    approval_service.add_argument(
        "--background", action="store_true", help="Run without keeping this terminal open."
    )
    restore = children.add_parser(
        "restore_backup", help="Restore an encrypted backup to a new vault."
    )
    restore.add_argument("archive", type=Path)
    restore.add_argument("destination", type=Path, help="New restored vault folder.")
    source_root = lifecycle.TEMPLATE_ROOT.parent
    if (source_root / "pyproject.toml").is_file():
        bundle = children.add_parser("build_zip", help="Build the private source archive.")
        bundle.add_argument("output", type=Path)
        bundle.add_argument("--repository", type=Path, default=source_root)
    atlas = children.add_parser(
        "atlas", help="Export a read-only Uni-Brain Atlas snapshot to HTML."
    )
    atlas.add_argument("output", type=Path, help="New HTML file outside the vault.")
    dashboard_open = groups["dashboard"].add_parser("open", help="Open the local vault dashboard.")
    dashboard_open.set_defaults(_command="dashboard open")
    dashboard_open.add_argument("--no-browser", action="store_true", help="Only print the URL.")
    return parser


def _add_parameters(parser: Parser, command: Command) -> None:
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=argparse.SUPPRESS,
        help="Maximum JSON response size in bytes.",
    )
    if command.name == "template":
        parser.add_argument(
            "--json",
            dest="format",
            action="store_const",
            const="json",
            default=argparse.SUPPRESS,
            help="Return JSON Schema.",
        )
    else:
        parser.add_argument(
            "--json", action="store_true", default=argparse.SUPPRESS, help="Write compact JSON."
        )
    if command.name == "check":
        parser.add_argument("--fix", choices=["ids"], help="Repair missing IDs (owner).")
    for param in parameters(command):
        name = param.name
        annotation = param.annotation
        optional = param.kind == param.KEYWORD_ONLY
        required = param.default is param.empty
        option = "--" + name.replace("_", "-") if optional else name
        options: dict[str, Any] = {}
        if optional:
            options.update(default=argparse.SUPPRESS, required=required)
        elif not required:
            options.update(nargs="?", default=argparse.SUPPRESS)
        if annotation is bool:
            options["action"] = "store_true"
        elif annotation is int or int in get_args(annotation):
            options["type"] = int
        elif annotation is float:
            options["type"] = float
        elif get_origin(annotation) is Literal:
            options["choices"] = get_args(annotation)
        elif command.name == "onboarding_cv" and name in {"records", "excerpts"}:
            options["type"] = _input_records
            options["help"] = "A JSON array, @FILE, or @- to read stdin."
        elif annotation == list[str]:
            options["nargs"] = "+"
        elif get_origin(annotation) is dict:
            options["type"] = _input_record
        elif get_origin(annotation) is list or list[str | None] in get_args(annotation):
            options["type"] = _input_records
            options["help"] = "A JSON array of records, @FILE, or @- to read stdin."
        elif any(get_origin(item) is list for item in get_args(annotation)):
            options["action"] = "append"
        elif annotation is Any:
            options["type"] = json.loads
        if name == "content":
            options["help"] = "Markdown, a JSON object, @FILE, or @- to read stdin."
        parser.add_argument(option, **options)


def _input_records(raw: str) -> list[Any]:
    """A JSON array of records from the argument, a file (@FILE) or stdin (@-)."""
    if raw == "@-":
        raw = sys.stdin.read()
    elif raw.startswith("@"):
        raw = Path(raw[1:]).read_text(encoding="utf-8-sig")
    value = json.loads(raw)
    if not isinstance(value, list):
        raise ArgumentError("Give the records as a JSON array: [{...}, {...}].")
    return value


def _input_record(raw: str) -> Any:
    if raw == "@-":
        raw = sys.stdin.read()
    elif raw.startswith("@"):
        raw = Path(raw[1:]).read_text(encoding="utf-8-sig")
    if raw.lstrip().startswith("{"):
        return json.loads(raw)
    return raw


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
    password = terminal.prompt("New master password: ", confirm=True)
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
            # Setup already displays the folder and instructions for opening it manually.
            return

    threading.Thread(target=launch, name="unibrain-open-obsidian", daemon=True).start()


def _setup_ai_handoff() -> None:
    print("\nLocal setup is complete. From this point onwards, use AI to continue onboarding.")
    print(f"Open this project in your AI coding app: {installation.installation_root()}")
    print("\nCopy and send this prompt:\n")
    print(
        "Continue my UniBrain onboarding. Read AGENTS.md, then run "
        "`uv run unibrain onboarding` and guide me through the remaining steps "
        "one question at a time. Use only my answers. Tell me when I need to "
        "review protected changes in the local browser approval center. "
        "Never ask for passwords in chat."
    )


def _start_approval_service(root: Path) -> None:
    from brain.interfaces.approval_bridge import start

    try:
        start(root)
        print("Starting local browser approvals. Your AI can request the review page when needed.")
    except (OSError, ValueError):
        print(
            "Could not start browser approvals. Owner terminal review remains available; "
            "retry with unibrain approval_service --background."
        )


def _setup(args: dict[str, Any]) -> Envelope:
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
            _start_approval_service(current)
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
        password = terminal.prompt("New master password: ", confirm=True)
        initialize = lifecycle.adopt if adopt else lifecycle.create
        initialize(target, lifecycle.TEMPLATE_ROOT, owner, password)
        print("Keep your master password safe; it cannot be recovered. Never paste it into chat.")
    # A full reset removes the owner and master-key files as well as personal records.
    # Reinitialize those privately before resuming the normal onboarding interview.
    if not (target / secret_store.CONFIG).is_file():
        owner = input("Owner name: ").strip()
        if not owner:
            raise ArgumentError("Enter the owner's name.")
        password = terminal.prompt("New master password: ", confirm=True)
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

    if gate.decisions(target).get("opened") != "confirmed":
        print(f"In Obsidian, choose Open folder as vault and select {target}.", flush=True)
        _open_obsidian_url("obsidian://open?" + urlencode({"path": str(target / "Home.md")}))
        while True:
            opened = input("Have you opened this folder in Obsidian? [y/N] ").strip().lower()
            if opened in {"y", "yes"}:
                gate.save_decision(target, "opened", "confirmed")
                break
            if opened in {"", "n", "no"}:
                print("Open the vault in Obsidian, then run setup again to continue here.")
                return response(gate.status(target))
            print("Please enter Y or N.")
    progress = gate.status(target)
    _start_approval_service(target)
    if progress["stage"] == "onboarding":
        _setup_ai_handoff()
    return response(progress)


def _reset(root: Path, args: dict[str, Any]) -> Envelope:
    _, plan = lifecycle.reset_plan(root, args["template"])
    inventory = plan.pop("inventory")
    if args["dry_run"]:
        return response(plan)
    print(json.dumps(plan, ensure_ascii=True, indent=2))
    answer = (
        input("Make an encrypted backup outside this vault before reset? [Y/n] ").strip().lower()
    )
    if answer not in {"", "y", "yes", "n", "no"}:
        raise ArgumentError("Answer yes or no before resetting.")
    if input(f"Type {root.name} to confirm reset: ") != root.name:
        raise ArgumentError("Reset cancelled.")
    saved = None
    if answer not in {"n", "no"}:
        target = lifecycle.default_backup(root)
        password = terminal.prompt("Backup password: ", confirm=True)
        lifecycle.backup(root, target, password)
        saved = str(target)
        print(f"Verified encrypted backup: {saved}")
    lifecycle.reset(root, args["template"], inventory)
    return response(
        {
            "vault": str(root),
            "reset": True,
            "backup": saved,
            "next_action": "Run uv run unibrain setup in your own terminal to choose a new master "
            "password, reopen the vault in Obsidian, and restart CV-first onboarding.",
        }
    )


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
        raise ArgumentError("Set the vault before unlock. Confidential reads are owner-only.")
    nested.pop("json")
    name = nested.pop("_command")
    if name not in CONFIDENTIAL_READS | {"write", "view export"}:
        raise ArgumentError("Supply a read command or an encrypted write after unlock.")
    if max_bytes is not None:
        nested.setdefault("max_bytes", max_bytes)
    key = secret_store.authenticate(root, terminal.prompt("Master password: "))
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
            root = None if name == "setup" else installation.bound_vault()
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
        role = args.pop("acting_role")
        if role and (not client or name in {"mcp", "unlock"}):
            raise ArgumentError("Use --acting-role with --client for a single CLI command.")
        if (
            name in {"setup", "create", "reset", "setup_ai", "build_zip", "restore_backup"}
            and client is not None
        ):
            raise ArgumentError("Vault setup and reset are available to the local owner.")
        if client is None and needs_owner_terminal(name, args) and not terminal.interactive():
            return _print(
                failure(
                    "owner-terminal",
                    "Owner-only commands run only from the owner's own interactive terminal. "
                    "AI assistants may propose supported changes but cannot approve them.",
                    "Open a terminal window yourself and run the command there.",
                ),
                compact=compact,
            )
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
            lifecycle.restore_backup(args["archive"], target, terminal.prompt("Backup password: "))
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
        if name not in {"mcp", "setup_ai", "review_window", "approval_service", "reset"} and (
            blocked := gate.check(root, name)
        ):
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
        if name == "reset":
            result = _reset(root, args)
            if not compact and not args["dry_run"] and result["ok"]:
                data = result["data"]
                print(f"\nUniBrain has been reset successfully.\nVault: {data['vault']}")
                if data["backup"]:
                    print(f"Encrypted backup saved to: {data['backup']}")
                else:
                    print("No backup was created, as you chose.")
                print("\nNext, run this command in your terminal for setting up UniBrain again:\n\n  uv run unibrain setup")
                print(
                    "\nSetup will help you choose a new master password and open your vault "
                    "in Obsidian.\nThen return to your AI assistant to restart onboarding "
                    "with your CV, or choose to skip the CV."
                )
                return 0
            return _print(result, compact=compact)
        if name == "setup_ai":
            return _print(_setup_ai(root, preview=args["preview"]), compact=compact)
        if name == "review_window":
            if client is not None:
                raise ArgumentError("The review window belongs to the local owner.")
            from brain.interfaces.approval_window import serve

            serve(root)
            return 0
        if name == "approval_service":
            from brain.interfaces import approval_bridge, approval_center

            if args["background"]:
                return _print(response(approval_bridge.start(root)), compact=compact)
            approval_center.serve(root, owner_service=True)
            return 0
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
