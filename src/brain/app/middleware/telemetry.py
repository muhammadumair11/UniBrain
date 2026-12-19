"""One trace span per command, and one index handle per command (nested calls get their own)."""

from brain import telemetry
from brain.app import registry
from brain.app.call import Call, Next
from brain.kernel.envelope import Envelope, encode


def middleware(call: Call, next: Next) -> Envelope:
    span_name = call.name if call.name in registry.engine_commands() else "unknown"
    with telemetry.command_span(span_name, call.session.actor) as span:
        with call.session.indexing():
            result = next(call)
        if telemetry.enabled():
            span["ok"] = result["ok"]
            span["error_codes"] = [error["code"] for error in result["errors"]]
            span["response_bytes"] = len(encode(result))
    return result
