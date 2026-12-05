"""Owner interactions shared by terminal prompts and the management app."""

import builtins
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Protocol

from brain.secrets import terminal


class Interaction(Protocol):
    def ask(self, label: str, *, secret: bool = False) -> str: ...
    def tell(self, text: str) -> None: ...


_current: ContextVar[Interaction | None] = ContextVar("owner_interaction", default=None)


@contextmanager
def use(interaction: Interaction) -> Iterator[None]:
    token = _current.set(interaction)
    try:
        yield
    finally:
        _current.reset(token)


def ask(label: str) -> str:
    current = _current.get()
    return current.ask(label) if current else builtins.input(label)


def tell(*values: Any, **kwargs: Any) -> None:
    current = _current.get()
    if current:
        current.tell(" ".join(str(value) for value in values))
    else:
        builtins.print(*values, **kwargs)


def password(label: str, *, confirm: bool = False) -> str:
    current = _current.get()
    if current is None:
        return terminal.prompt(label, confirm=confirm)
    value = current.ask(label, secret=True)
    if not value:
        raise ValueError("Enter a nonempty password.")
    if confirm and value != current.ask("Confirm password", secret=True):
        raise ValueError("The passwords did not match. Please try again.")
    return value


def review_plan(preview: dict[str, Any]) -> bool | None:
    """An optional full-screen preview; console callers print the same plan as text."""
    current = _current.get()
    review = getattr(current, "review", None)
    return bool(review(preview)) if review else None


def show_handoff(prompt: str, project: str) -> None:
    """Present a copyable prompt when the active interface supports it."""
    present = getattr(_current.get(), "handoff", None)
    if present:
        present(prompt, project)
