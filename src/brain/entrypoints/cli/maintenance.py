"""Maintenance from the CLI: the owner runs it locally; AI callers get a chat decision instead.

The command sets below are rebuilt with setup and maintenance in P6.
"""

from brain.app import registry
from brain.entrypoints.cli.engine import invoke
from brain.entrypoints.cli.invocation import Invocation
from brain.entrypoints.cli.output import emit
from brain.interfaces.interaction import TERMINAL, ArgumentError
from brain.kernel.envelope import response

SCOPE_COMMANDS = {"disconnect": "disconnect", "vault delete": "delete", "reset": "vault"}
RECORD_COMMANDS = frozenset({"delete", "forget record", "archive"})
MANAGEMENT_PREFIXES = ("reset", "vault ", "backup ")
MANAGEMENT_COMMANDS = frozenset(
    {"disconnect", "service stop", "recover", "archive", "delete", "forget record", "settings edit"}
)


def _scope(name: str) -> str | None:
    return name.removeprefix("reset ") if name.startswith("reset ") else SCOPE_COMMANDS.get(name)


def reroute_scope(call: Invocation) -> int | None:
    """AI callers asking for a reset, disconnect or vault deletion get a maintenance plan."""
    scope = _scope(call.name)
    if call.shell_client is None or scope is None:
        return None
    if call.root is None:
        raise ArgumentError("Set up a vault before preparing maintenance.")
    if call.args.get("dry_run"):
        from brain.onboarding.management import plan

        return emit(response(plan(scope).preview()), compact=call.compact)
    return invoke(call, "maintenance plan", {"scope": scope})


def reroute_record(call: Invocation) -> int | None:
    """AI callers archiving, deleting or forgetting a record go through the engine."""
    name, args = call.name, call.args
    if call.shell_client is None or name not in RECORD_COMMANDS:
        return None
    if call.root is None:
        raise ArgumentError("Set up a vault before changing records.")
    command = "update_field" if name == "archive" else "maintenance record"
    if name != "archive" and args.get("dry_run"):
        from brain.onboarding.management import record_plan

        return emit(
            response(record_plan(args["ref"], forget=name == "forget record").preview()),
            compact=call.compact,
        )
    arguments = (
        {"ref": args["ref"], "name": "status", "value": "archived"}
        if name == "archive"
        else {"ref": args["ref"], "forget": name == "forget record"}
    )
    return invoke(call, command, arguments)


def management_action(call: Invocation) -> int | None:
    """The owner's local maintenance commands, previewed before anything is removed."""
    name = call.name
    if name not in registry.local_commands() or not (
        name.startswith(MANAGEMENT_PREFIXES) or name in MANAGEMENT_COMMANDS
    ):
        return None
    from brain.entrypoints.cli.owner_actions import describe, run

    result = run(name, call.args, ui=TERMINAL)
    if call.compact or call.args.get("dry_run"):
        return emit(result, compact=call.compact)
    TERMINAL.tell(describe(result))
    return 0 if result["ok"] else 1
