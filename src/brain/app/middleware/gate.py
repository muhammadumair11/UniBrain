"""The fail-closed setup gate: nothing runs before setup and onboarding allow it."""

from brain.app.call import Call, Next
from brain.kernel.envelope import Envelope
from brain.onboarding import gate


def middleware(call: Call, next: Next) -> Envelope:
    # Called through the module so tests and reference captures can replace it.
    if blocked := gate.check(call.session.root, call.name, index=call.session.index):
        return blocked
    return next(call)
