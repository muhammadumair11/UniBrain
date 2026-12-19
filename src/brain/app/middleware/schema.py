"""Validate arguments against the command's input schema and take out ``max_bytes``."""

from brain.app import schema
from brain.app.call import Call, Next
from brain.kernel.envelope import Envelope


def middleware(call: Call, next: Next) -> Envelope:
    assert call.command is not None
    checked = schema.validate(call.command, call.args)
    if not isinstance(checked, tuple):
        return checked
    call.args, call.max_bytes = checked
    return next(call)
