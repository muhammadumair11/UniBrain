"""Run one command through the middleware pipeline.

Each middleware receives the call and the next step, and returns an envelope. The order in
``_pipeline()`` is the behaviour contract described in plan/07 ("As built in P2"). The bus is
re-entrant: handlers may dispatch further commands (chat actions, operations).
"""

from functools import partial
from typing import Any

from brain.app.call import Call, Middleware, Next
from brain.app.session import Session
from brain.kernel.envelope import Envelope


def _handler(call: Call) -> Envelope:
    assert call.command is not None
    return call.command.handler(call.session, **call.args)


def _pipeline() -> tuple[Middleware, ...]:
    from brain.app.middleware import (
        access,
        availability,
        consent,
        errors,
        garden,
        gate,
        runtime,
        schema,
        session_warning,
        size_limit,
        telemetry,
    )

    return (
        telemetry.middleware,
        availability.middleware,
        gate.middleware,
        schema.middleware,
        size_limit.middleware,
        session_warning.middleware,
        errors.middleware,
        consent.middleware,
        runtime.middleware,
        garden.middleware,
        access.middleware,
    )


def _chain(steps: tuple[Middleware, ...], last: Next) -> Next:
    for step in reversed(steps):
        last = partial(step, next=last)
    return last


def dispatch(session: Session, name: str, arguments: dict[str, Any]) -> Envelope:
    """Run one command for one session; calls on one session run one at a time."""
    with session.calls:
        # Handlers run nested commands through ``session.dispatch``, which comes back here.
        session.dispatcher = dispatch
        return _chain(_pipeline(), _handler)(Call(session, name, arguments))
