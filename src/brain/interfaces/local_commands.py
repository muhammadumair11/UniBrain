"""Typed declarations for local-only commands, never exposed as AI tools."""

from functools import partial
from pathlib import Path
from typing import Any, Literal

from brain.interfaces.command_registry import command
from brain.onboarding.vault import TEMPLATE_ROOT

local = partial(command, local=True)


@local("manage", "Open the interactive UniBrain management app.", private_input=True)
def manage() -> None: ...


@local("setup", "Set up, resume, or recover this installation.", private_input=True)
def setup(
    path: Path | None = None, *, rebind: bool = False, obsidian: Path | None = None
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
def dashboard_open(*, no_browser: bool = False) -> None: ...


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


def registered() -> dict[str, Any]:
    """Import target for declaration discovery without adding another command list."""
    from brain.interfaces.command_registry import LOCAL_COMMANDS

    return LOCAL_COMMANDS
