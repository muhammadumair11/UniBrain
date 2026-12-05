"""Declare an engine command once, for CLI, MCP and management discovery."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from brain.interfaces.response import Envelope


@dataclass(frozen=True)
class Command:
    name: str
    handler: Callable[..., Envelope]
    description: str
    example: str
    requires_confirmation: bool = False
    private_input: bool = False


COMMANDS: dict[str, Command] = {}
LOCAL_COMMANDS: dict[str, Command] = {}
F = TypeVar("F", bound=Callable[..., Any])


def command(
    name: str,
    description: str = "",
    example: str = "",
    *,
    requires_confirmation: bool = False,
    local: bool = False,
    private_input: bool = False,
) -> Callable[[F], F]:
    """Register metadata without wrapping the function or changing its signature."""

    def register(handler: F) -> F:
        registry = LOCAL_COMMANDS if local else COMMANDS
        if name in registry:
            raise ValueError(f"Duplicate command: {name}")
        registry[name] = Command(
            name,
            handler,
            description or handler.__doc__ or name,
            example or name,
            requires_confirmation,
            private_input,
        )
        return handler

    return register
