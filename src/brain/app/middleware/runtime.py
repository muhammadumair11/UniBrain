"""Give the call its request context: the session's role, permission state and task stamps.

Nested calls (a chat action, a task preview) inherit the outer call's task identifiers, purpose
and consent; the outer context comes back when the call ends.
"""

from brain.app.call import Call, Next
from brain.kernel.envelope import Envelope


def middleware(call: Call, next: Next) -> Envelope:
    session = call.session
    with session.scoped(session.call_context()):
        return next(call)
