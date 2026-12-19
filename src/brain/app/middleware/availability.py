"""Refuse unknown names, local commands and private input before anything else runs."""

from brain.app import registry
from brain.app.call import Call, Next
from brain.kernel.envelope import Envelope, failure


def middleware(call: Call, next: Next) -> Envelope:
    command = registry.get(call.name)
    if command is None or command.local or (command.private_input and not call.session.owner):
        return failure(
            "unknown-command", "This command is unavailable.", "List available commands."
        )
    call.command = command
    return next(call)
