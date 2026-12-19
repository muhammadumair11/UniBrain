"""The ``unibrain`` entry point: parse, apply the global checks, then run the first step that
handles the command. The step order is the old CLI's order, so the same error wins."""

from collections.abc import Callable

from brain import telemetry
from brain.entrypoints.cli import (
    before_vault,
    engine,
    hooks,
    maintenance,
    setup_commands,
    with_vault,
)
from brain.entrypoints.cli.invocation import Invocation, check_client_name, prepare
from brain.entrypoints.cli.output import emit
from brain.interfaces.interaction import ArgumentError
from brain.kernel.envelope import failure
from brain.secrets import store as secret_store

Step = Callable[[Invocation], int | None]
STEPS: tuple[Step, ...] = (
    before_vault.private_terminal,
    maintenance.reroute_scope,
    maintenance.reroute_record,
    maintenance.management_action,
    before_vault.build_zip,
    before_vault.doctor,
    setup_commands.run,
    before_vault.setup,
    before_vault.onboarding,
    before_vault.create,
    before_vault.restore_backup,
    hooks.run,
    with_vault.require_vault,
    with_vault.dashboard_open,
    with_vault.atlas,
    with_vault.setup_ai,
    check_client_name,
    with_vault.mcp,
    with_vault.unlock,
)


def main(argv: list[str] | None = None) -> int:
    telemetry.safe_configure()
    try:
        call = prepare(argv)
        for step in STEPS:
            if (code := step(call)) is not None:
                return code
        return engine.run(call)
    except secret_store.SecretStoreError as exc:
        return emit(
            failure("secret-store", str(exc), "Check the vault and run unibrain secret --help.")
        )
    except (ArgumentError, OSError, ValueError, EOFError) as exc:
        return emit(failure("arguments", str(exc), "Run unibrain --help or check the input file."))
