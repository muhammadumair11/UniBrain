"""An owner-agreed scoped grant lowers a review to automatic within its exact limits."""

from pathlib import Path
from typing import Any

from brain.agency import grants
from brain.agency.rules.base import Rule
from brain.history.changelog import FileChange
from brain.kernel.context import RequestContext
from brain.kernel.policy import Decision


class ScopedGrant(Rule):
    name = "scoped-grant"
    order = 999
    summary = (
        "A matching task, session or standing grant lets routine memory-record work apply; "
        "it never lowers a forced review or a protected change."
    )

    def evaluate(
        self,
        root: Path,
        op: str,
        by: str,
        files: list[FileChange],
        details: dict[str, Any],
        context: RequestContext,
    ) -> tuple[Decision, dict[str, Any]] | None:
        grant = grants.match(root, op, by, files, details, context)
        if grant is None:
            return None
        return self.apply(f"Grant {grant['id']} covers this change."), grant
