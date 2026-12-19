"""CLI steps that run before a configured vault is required."""

from pathlib import Path

from brain.entrypoints.cli.invocation import Invocation, needs_owner_terminal
from brain.entrypoints.cli.output import emit
from brain.features.health.commands import doctor_report
from brain.interfaces.interaction import TERMINAL
from brain.kernel.envelope import failure, response
from brain.onboarding import gate
from brain.onboarding import vault as lifecycle
from brain.onboarding.setup import local
from brain.secrets import terminal


def private_terminal(call: Invocation) -> int | None:
    """Passwords and interactive screens need a person at this terminal, never a chat."""
    if (
        call.client is None
        and needs_owner_terminal(call.name, call.args)
        and not terminal.interactive()
    ):
        return emit(
            failure(
                "private-input",
                "Private credential entry requires an interactive interface. "
                "Keep passwords out of chat; all approval decisions happen in chat.",
                "Open a terminal window yourself and run the command there.",
            ),
            compact=call.compact,
        )
    return None


def build_zip(call: Invocation) -> int | None:
    if call.name != "build_zip":
        return None
    args = call.args
    files = lifecycle.build_zip(args["repository"], args["output"])
    result = response({"files": files, "path": str(args["output"].resolve())})
    return emit(result, compact=call.compact)


def doctor(call: Invocation) -> int | None:
    if call.name != "doctor":
        return None
    target = Path(call.root).expanduser().resolve() if call.root else None
    return emit(doctor_report(target), compact=call.compact)


def setup(call: Invocation) -> int | None:
    if call.name != "setup":
        return None
    from brain.interfaces.setup_wizard import run_setup

    result = run_setup(call.args, TERMINAL)
    compact = call.compact
    if (
        not compact
        and result["ok"]
        and result["data"]
        and result["data"].get("stage") == "onboarding"
    ):
        return 0
    if not compact and result["ok"]:
        from brain.entrypoints.cli.owner_actions import describe

        TERMINAL.tell(describe(result))
        return 0
    return emit(result, compact=compact)


def onboarding(call: Invocation) -> int | None:
    if call.name != "onboarding":
        return None
    try:
        return emit(response(gate.status(call.root, index=None)), compact=call.compact)
    except (OSError, ValueError, KeyError, TypeError):
        repair = {
            "stage": "repair",
            "ready": False,
            "next_action": "Run unibrain setup --rebind locally to repair settings.",
        }
        return emit(gate.rejection(repair), compact=call.compact)


def create(call: Invocation) -> int | None:
    if call.name != "create":
        return None
    if call.root is not None:
        return emit(response(gate.status(call.root, index=None)), compact=call.compact)
    from brain.interfaces.create_wizard import create_vault

    return emit(create_vault(None, call.args, TERMINAL), compact=call.compact)


def restore_backup(call: Invocation) -> int | None:
    if call.name != "restore_backup":
        return None
    target = local.validate_location(call.args["destination"])
    lifecycle.restore_backup(call.args["archive"], target, TERMINAL.password("Backup password: "))
    result = response(
        {
            "restored": str(target),
            "next_action": "Run unibrain setup PATH --rebind to use the restored folder.",
        }
    )
    return emit(result, compact=call.compact)
