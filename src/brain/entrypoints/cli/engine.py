"""Run an engine command through the command bus for the resolved caller."""

from typing import Any

from brain.app import registry
from brain.app.bus import dispatch
from brain.app.schema import parameters
from brain.entrypoints.cli import sessions
from brain.entrypoints.cli.inputs import input_record
from brain.entrypoints.cli.invocation import Invocation
from brain.entrypoints.cli.output import emit
from brain.interfaces.interaction import ArgumentError
from brain.secrets import terminal

# CLI spellings of engine commands.
ALIASES = {("check", "ids"): "fix_ids"}


def run(call: Invocation) -> int:
    name, args = call.name, call.args
    if name == "check":
        name = ALIASES.get((name, args.pop("fix", None)), name)
    command = registry.engine_commands().get(name)
    if command and any(param.name == "content" for param in parameters(command)):
        args["content"] = input_record(args["content"])
    return invoke(call, name, args)


def invoke(call: Invocation, name: str, args: dict[str, Any]) -> int:
    actor = (
        f"ai:{call.client}"
        if call.client
        else ("owner" if terminal.interactive() else "ai:local-shell")
    )
    assert call.root is not None
    role = call.role.strip().casefold() if call.role else None
    if not call.session:
        session = sessions.one_shot(call.root, actor, role)
        result = dispatch(session, name, args)
        sessions.save_continuation(session, result["data"])
        return emit(result, compact=call.compact or "max_bytes" in args)
    if call.session == sessions.NEW and name != "session_start":
        raise ArgumentError("Use --session new only with session_start.")
    starting = name == "session_start"
    with sessions.opened(
        call.session, root=call.root, actor=actor, role=role, starting=starting
    ) as (session_id, session):
        result = dispatch(session, name, args)
        # session_end resets the state before its git commit, so a failed commit still ends it.
        ended = name == "session_end" and not session.started and session.mode == "normal"
    if result["ok"] and starting:
        result["data"] = {
            **result["data"],
            "session_id": session_id,
            "session_next": f"Pass --session {session_id} (or set UNIBRAIN_SESSION) on later "
            "commands; end with session_end.",
        }
    if ended:
        sessions.end(session_id)
    return emit(result, compact=call.compact or "max_bytes" in args)
