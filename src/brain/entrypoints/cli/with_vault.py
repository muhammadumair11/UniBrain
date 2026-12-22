"""CLI steps that need the configured vault, after the setup gate."""

from pathlib import Path

from brain.entrypoints.cli.invocation import Invocation
from brain.entrypoints.cli.output import emit
from brain.entrypoints.cli.unlock import unlocked_command
from brain.interfaces.interaction import TERMINAL, ArgumentError
from brain.kernel.envelope import failure, response
from brain.onboarding import gate
from brain.onboarding.setup import local

# MCP must stay connected while locked so tool calls can explain the next setup step.
GATE_EXEMPT = frozenset({"mcp", "setup_ai", "reset"})


def require_vault(call: Invocation) -> int | None:
    """Stop with a setup hint when there is no vault; apply the setup gate."""
    if call.name == "mcp" and (call.root is None or not call.root.is_dir()):
        call.root = local.installation_root()
    if not call.root or not Path(call.root).is_dir():
        return emit(
            failure(
                "setup-required",
                "UniBrain requires Obsidian and an initialized vault.",
                "Run `uv run unibrain setup_status` and follow its next action. "
                "Then complete onboarding.",
            ),
            compact=call.compact,
        )
    call.root = Path(call.root).resolve()
    if call.name not in GATE_EXEMPT and (blocked := gate.check(call.root, call.name, index=None)):
        return emit(blocked, compact=call.compact)
    return None


def dashboard_open(call: Invocation) -> int | None:
    if call.name != "dashboard open":
        return None
    from brain.interfaces.dashboard_server import serve as serve_dashboard

    assert call.root is not None
    serve_dashboard(call.root, open_browser=not call.args["no_browser"], city=call.args["city"])
    return 0


def atlas(call: Invocation) -> int | None:
    if call.name != "atlas":
        return None
    from brain.interfaces.dashboard_page import export
    from brain.kernel.types.resolve import load_registry

    assert call.root is not None
    export(call.root, load_registry(call.root), call.args["output"])
    return emit(response({"path": str(call.args["output"].resolve())}), compact=call.compact)


def setup_ai(call: Invocation) -> int | None:
    if call.name != "setup_ai":
        return None
    assert call.root is not None
    from brain.interfaces.client_setup import configure_clients

    return emit(
        configure_clients(call.root, TERMINAL, preview=call.args["preview"]), compact=call.compact
    )


def mcp(call: Invocation) -> int | None:
    if call.name != "mcp":
        return None
    if not call.client:
        raise ArgumentError("Supply a server-side --client name before mcp.")
    if "max_bytes" in call.args:
        raise ArgumentError("Set max_bytes in individual MCP tool calls.")
    try:
        from brain.interfaces.mcp_server import run_server
    except ImportError:
        return emit(
            failure(
                "missing-sdk",
                "The MCP server dependencies are unavailable.",
                "Install the project's mcp extra.",
            ),
            compact=call.compact,
        )
    assert call.root is not None
    run_server(call.root, call.client, **call.args)
    return 0


def unlock(call: Invocation) -> int | None:
    if call.name != "unlock":
        return None
    if call.client:
        raise ArgumentError("Confidential unlock is available to the local owner.")
    assert call.root is not None
    args = call.args
    result = unlocked_command(call.root, args["local_command"], args.get("max_bytes"))
    return emit(result, compact=call.compact or "max_bytes" in args)
