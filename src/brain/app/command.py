"""Declare a command once: its handler, help text and the flags the pipeline reads.

Flags replace the name lists the dispatcher used to keep (see plan/07, "Command flags").
Declaring a command adds it to ``DECLARED``; finding and listing commands is ``brain.app.registry``.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, TypeVar

from brain.kernel.envelope import Envelope

F = TypeVar("F", bound=Callable[..., Any])
GardenRule = Literal["one", "records", "refuse"]


@dataclass(frozen=True)
class Command:
    name: str
    handler: Callable[..., Envelope]
    description: str
    example: str
    requires_confirmation: bool = False
    private_input: bool = False
    local: bool = False
    """Local command for the owner's terminal; never offered to AI clients."""
    consent: Callable[[Any, dict[str, Any]], bool] | None = None
    """Extra condition that makes a call consequential, given the session and arguments."""
    confidential_read: bool = False
    """May run on an unlocked confidential grant for the requested purpose."""
    edits_ref: bool = False
    """Non-owners may only edit a ``ref`` they can see; checked inside the vault lock."""
    link_target: str | None = None
    """Argument naming a second note that must also resolve (and be visible for contradicts)."""
    garden: GardenRule | None = None
    """Gardener budget: one unit, one per record, or refused outright."""
    warns_unstarted: bool = True
    """Warn persistent sessions that have not called session_start."""
    response_limit: Literal["truncate", "fail"] = "truncate"
    """Over-limit successes are truncated, or fail when partial data would mislead."""
    read_only: bool | None = None
    """Explicit MCP side-effect classification; None retains the client's conservative default."""


DECLARED: dict[str, Command] = {}
"""Every command declared so far; ``brain.app.registry`` imports the features that fill it."""


def declare(cmd: Command) -> None:
    if cmd.name in DECLARED:
        raise ValueError(f"Duplicate command: {cmd.name}")
    DECLARED[cmd.name] = cmd


def command(name: str, description: str = "", example: str = "", **flags: Any) -> Callable[[F], F]:
    """Register metadata without wrapping the function or changing its signature."""

    def register(handler: F) -> F:
        declare(
            Command(name, handler, description or handler.__doc__ or name, example or name, **flags)
        )
        return handler

    return register
