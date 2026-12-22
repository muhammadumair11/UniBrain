"""Local commands for the owner's terminal, never offered to AI clients.

The signatures declare CLI arguments; the CLI steps in ``brain.entrypoints.cli`` and the
management actions carry them out.
"""

from functools import partial
from pathlib import Path
from typing import Literal

from brain.app.command import command
from brain.onboarding.vault import TEMPLATE_ROOT

local = partial(command, local=True)


@local("setup", "Set up, resume, or recover this installation.", private_input=True)
def setup(
    path: Path | None = None, *, rebind: bool = False, obsidian: Path | None = None
) -> None: ...


@local(
    "setup_status",
    "Show every setup step, what was found and the next action. Reads only; changes nothing.",
)
def setup_status() -> None: ...


@local(
    "client_hook",
    "Run by an AI client's session hooks: start or end this conversation's UniBrain session.",
)
def client_hook(event: Literal["session-start", "session-end"]) -> None: ...


@local(
    "setup_plan",
    "Preview a setup step that changes files, for the owner to decide in chat.",
)
def setup_plan(
    step: Literal["vault-setup", "client-connect"],
    *,
    folder: Path | None = None,
    name: str | None = None,
    skip_permissions: bool = False,
) -> None: ...


@local("setup_decide", "Apply, reject or rethink a previewed setup step with the owner's words.")
def setup_decide(
    action: str,
    *,
    digest: str,
    decision: Literal["approve", "reject", "rethink"],
    confirmation: str,
) -> None: ...


@local(
    "manage_status",
    "Show the connected vault, backups and any interrupted operation. Reads only.",
)
def manage_status() -> None: ...


@local(
    "manage_plan",
    "Preview an owner operation (backups, vault switch, recovery, repairs, credentials) for the "
    "owner to decide in chat.",
)
def manage_plan(
    operation: Literal[
        "backup-create",
        "backup-restore",
        "backup-delete",
        "vault-move",
        "recover",
        "repair-settings",
        "repair-decisions",
        "credential-add",
        "credential-rotate",
    ],
    *,
    destination: Path | None = None,
    archive: Path | None = None,
    folder: Path | None = None,
    name: str | None = None,
) -> None: ...


@local(
    "manage_decide", "Apply, reject or rethink a previewed owner operation with the owner's words."
)
def manage_decide(
    action: str,
    *,
    digest: str,
    decision: Literal["approve", "reject", "rethink"],
    confirmation: str,
) -> None: ...


@local(
    "setup_apply",
    "Run a setup step that needs no preview: record the owner's name, or set the master "
    "password privately.",
)
def setup_apply(
    step: Literal["identity", "master-password"], *, name: str | None = None
) -> None: ...


@local("reset", "Choose what to reset; preview before removing information.")
def reset(*, template: Path = TEMPLATE_ROOT, dry_run: bool = False) -> None: ...


@local("create", "Create a UniBrain vault.", private_input=True)
def create(
    *, template: Path = TEMPLATE_ROOT, open: bool = False, setup_ai: bool = False
) -> None: ...


@local("setup_ai", "Preview and configure supported AI clients.", private_input=True)
def setup_ai(*, preview: bool = False) -> None: ...


@local("restore_backup", "Restore an encrypted backup into a new folder.", private_input=True)
def restore_backup(archive: Path, destination: Path) -> None: ...


@local("atlas", "Export an Atlas snapshot.")
def atlas(output: Path) -> None: ...


@local("dashboard open", "Open the local dashboard.")
def dashboard_open(*, no_browser: bool = False, city: bool = False) -> None: ...


@local("build_zip", "Build a source archive.")
def build_zip(output: Path, *, repository: Path = TEMPLATE_ROOT.parent) -> None: ...


@command("mcp", "Run the MCP server.", local=True)
def mcp(
    *, transport: Literal["stdio", "http"] = "stdio", host: str | None = None, port: int = 8765
) -> None: ...


@local("unlock", "Run a confidential read or encrypted write locally.")
def unlock(local_command: list[str], *, confidential: bool) -> None: ...


@local("vault switch", "Choose another vault without deleting the current one.")
def vault_switch(path: Path) -> None: ...


@local("vault locate", "Reconnect a moved vault.")
def vault_locate(path: Path) -> None: ...


@local("vault delete", "Preview and delete the configured vault folder.")
def vault_delete(*, dry_run: bool = False) -> None: ...


@local("disconnect", "Forget this installation's binding and integrations; keep notes.")
def disconnect(*, dry_run: bool = False) -> None: ...


@local("backup create", "Create a verified encrypted backup outside the vault.")
def backup_create(destination: Path | None = None) -> None: ...


@local("backup list", "List backups registered by this installation.")
def backup_list() -> None: ...


@local("backup restore", "Restore an encrypted backup into a new folder.")
def backup_restore(archive: Path, destination: Path) -> None: ...


@local("backup delete", "Delete an explicitly selected registered backup.")
def backup_delete(archive: Path, *, dry_run: bool = False) -> None: ...


@local("recover", "Roll back an interrupted management operation.")
def recover() -> None: ...


@local("vault open", "Open the configured vault in Obsidian.")
def vault_open() -> None: ...


@local("archive", "Archive one record while keeping its history.")
def archive(ref: str) -> None: ...


@local("delete", "Preview and delete a selected record; history is retained.")
def delete(ref: str, *, dry_run: bool = False) -> None: ...


@local("forget record", "Remove a record and matching local historical copies.")
def forget_record(ref: str, *, dry_run: bool = False) -> None: ...


@local("settings edit", "Choose preferences and review their effect.")
def settings_edit() -> None: ...


# All reset scopes use one implementation and one typed signature.
for scope in ("content", "vault", "settings", "onboarding", "cache", "everything"):
    local(f"reset {scope}", f"Preview and reset {scope}.")(reset)
