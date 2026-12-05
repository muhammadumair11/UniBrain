"""Short-lived execution context established only after an exact chat confirmation."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

CURRENT: ContextVar[dict[str, Any] | None] = ContextVar("confirmed_chat_decision", default=None)


def allowed(actor: str | None = None) -> bool:
    current = CURRENT.get()
    return current is not None and (actor is None or current["actor"] == actor)


@contextmanager
def decision(actor: str, target: str, confirmation: str) -> Iterator[None]:
    token = CURRENT.set({"actor": actor, "target": target, "confirmation": confirmation})
    try:
        yield
    finally:
        CURRENT.reset(token)
