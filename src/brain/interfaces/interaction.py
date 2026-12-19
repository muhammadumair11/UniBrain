"""Owner interactions for terminal prompts.

An ``Owner`` is passed explicitly to every owner workflow. ``TERMINAL`` prompts on standard
input and prints to standard output; checks pass a scripted ``Owner`` instead.
"""

import builtins
from dataclasses import dataclass
from typing import Any, Protocol

from brain.secrets import terminal


class ArgumentError(ValueError):
    """The owner's input to a command or flow was not usable; the CLI shows usage help."""


class Interaction(Protocol):
    def ask(self, label: str, *, secret: bool = False) -> str: ...
    def tell(self, text: str) -> None: ...


@dataclass(frozen=True)
class Owner:
    """Where owner prompts go: the terminal, or an interface that implements ``Interaction``."""

    interaction: Interaction | None = None

    def ask(self, label: str) -> str:
        current = self.interaction
        return current.ask(label) if current else builtins.input(label)

    def tell(self, *values: Any, **kwargs: Any) -> None:
        current = self.interaction
        if current:
            current.tell(" ".join(str(value) for value in values))
        else:
            builtins.print(*values, **kwargs)

    def password(self, label: str, *, confirm: bool = False) -> str:
        current = self.interaction
        if current is None:
            return terminal.prompt(label, confirm=confirm)
        value = current.ask(label, secret=True)
        if not value:
            raise ValueError("Enter a nonempty password.")
        if confirm and value != current.ask("Confirm password", secret=True):
            raise ValueError("The passwords did not match. Please try again.")
        return value

    def review_plan(self, preview: dict[str, Any]) -> bool | None:
        """An optional full-screen preview; console callers print the same plan as text."""
        review = getattr(self.interaction, "review", None)
        return bool(review(preview)) if review else None

    def show_handoff(self, prompt: str, project: str) -> None:
        """Present a copyable prompt when the interface supports it."""
        present = getattr(self.interaction, "handoff", None)
        if present:
            present(prompt, project)


TERMINAL = Owner()
