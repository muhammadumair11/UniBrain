"""Git behind the ``History`` port (``kernel/ports.py``)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from brain.history import gitbatch


@dataclass(frozen=True)
class GitHistory:
    root: Path

    def commit(
        self, *, by: str, reason: str | None = None, init: bool = False
    ) -> gitbatch.CommitResult:
        return gitbatch.commit(self.root, by=by, reason=reason, init=init)

    def messages(self) -> list[str]:
        return gitbatch.messages(self.root)
