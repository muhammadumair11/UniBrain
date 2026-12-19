"""One parsed CLI call: the command, its arguments, the vault and who is calling.

``prepare`` applies the global checks that hold for every command, in their original order.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from brain.app import registry
from brain.entrypoints.cli.parser import Parser
from brain.interfaces.interaction import ArgumentError
from brain.kernel.env import env_value
from brain.onboarding.setup import local
from brain.secrets import terminal

CLIENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
# Commands that run before, or repair, the installation binding.
UNBOUND = frozenset(
    {
        "setup",
        "setup_status",
        "setup_plan",
        "setup_decide",
        "setup_apply",
        "recover",
        "manage_status",
        "manage_plan",
        "manage_decide",
    }
)
REPAIR_TOLERANT = frozenset({"mcp", "onboarding", "doctor", "client_hook"})
NO_ACTING_ROLE = frozenset({"mcp", "unlock"})


@dataclass
class Invocation:
    name: str
    args: dict[str, Any]
    compact: bool
    root: Path | None
    client: str | None
    shell_client: str | None
    """The AI client name, or ``local-shell`` when nobody is at the terminal."""
    role: str | None
    session: str | None = None
    """The CLI session id (or ``new``), from ``--session`` or ``UNIBRAIN_SESSION``."""


def needs_owner_terminal(name: str, args: dict[str, Any]) -> bool:
    """Only private credential or interactive UI input needs the owner's own terminal."""
    command = registry.get(name)
    return bool(command and command.private_input)


def _root(name: str) -> Path | None:
    try:
        return None if name in UNBOUND else local.bound_vault()
    except (OSError, ValueError):
        if name not in REPAIR_TOLERANT:
            raise ArgumentError("Installation settings need repair. Run setup --rebind.") from None
        return None


def prepare(argv: list[str] | None) -> Invocation:
    args = vars(Parser().parse_args(argv))
    name = args.pop("_command")
    compact = args.pop("json")
    explicit = args.pop("vault") or env_value("VAULT")
    root = _root(name)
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
    if role and (not client or name in NO_ACTING_ROLE):
        raise ArgumentError("Use --acting-role with --client for a single CLI command.")
    local = registry.local_commands()
    if name in local and local[name].private_input and client is not None:
        raise ArgumentError(
            "This interface needs private credential input; keep passwords out of chat."
        )
    # --session wins over the environment; commands before the vault binding have no session.
    session = None if name in UNBOUND else (args.pop("session") or env_value("SESSION") or None)
    args.pop("session", None)
    return Invocation(name, args, compact, root, client, shell_client, role, session)


def check_client_name(call: Invocation) -> int | None:
    if call.client is not None and not CLIENT_NAME.fullmatch(call.client):
        raise ArgumentError(
            "Use a client name containing letters, digits, dots, dashes or underscores."
        )
    return None
