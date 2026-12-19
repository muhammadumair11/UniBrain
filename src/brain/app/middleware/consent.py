"""Consequential commands from AI clients become a chat decision preview first."""

from brain.app import migration
from brain.app.call import Call, Next
from brain.app.middleware.session_warning import CONSENT_PREVIEW
from brain.kernel.envelope import Envelope, response


def middleware(call: Call, next: Next) -> Envelope:
    command, session = call.command, call.session
    assert command is not None
    if refused := migration.blocked(call):
        return refused
    consequential = command.requires_confirmation or (
        command.consent is not None and command.consent(session, call.args)
    )
    if consequential and not session.owner and not session.consented():
        from brain.orchestration.chat_actions import prepare

        preview = response(prepare(session, call.name, call.args))
        call.notes.add(CONSENT_PREVIEW)
        return preview
    return next(call)
