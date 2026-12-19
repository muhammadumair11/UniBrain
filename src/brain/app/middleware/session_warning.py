"""Remind persistent sessions to call session_start before relying on vault context."""

from brain.app.call import Call, Next
from brain.kernel.envelope import Envelope, message

CONSENT_PREVIEW = "consent-preview"


def middleware(call: Call, next: Next) -> Envelope:
    assert call.command is not None
    result = next(call)
    session = call.session
    if (
        session.persistent
        and not session.started
        and call.command.warns_unstarted
        and CONSENT_PREVIEW not in call.notes
    ):
        result["warnings"].append(
            message(
                "session-not-started",
                "The session has not started.",
                "Call session_start for vault context.",
            )
        )
    return result
