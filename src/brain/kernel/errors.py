"""Domain errors that carry their own error code and fix hint.

The command pipeline turns any ``BrainError`` into a failure envelope with ``code``,
``str(exc)`` and ``fix``. Each class keeps its original built-in base (``ValueError``,
``RuntimeError``...) so existing ``except`` clauses still catch it.
"""

from typing import ClassVar


class BrainError(Exception):
    code: ClassVar[str] = "error"
    fix: ClassVar[str] = "Check the input and retry."
