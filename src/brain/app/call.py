"""One command call as it passes through the middleware pipeline, and the step types."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from brain.app.command import Command
from brain.app.session import Session
from brain.kernel.envelope import DEFAULT_BYTES, Envelope


@dataclass
class Call:
    session: Session
    name: str
    args: dict[str, Any]
    command: Command | None = None
    max_bytes: int = DEFAULT_BYTES
    notes: set[str] = field(default_factory=set)
    """Markers one middleware leaves for an outer one, such as a consent preview."""


Next = Callable[[Call], Envelope]
Middleware = Callable[[Call, Next], Envelope]
