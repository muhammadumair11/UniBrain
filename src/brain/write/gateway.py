"""Shared authorization: routine writes apply; consequential changes wait for chat.

Validation, privacy, role limits and conflict checks remain mandatory. Explicit
chat confirmation authorizes the displayed proposal without impersonating a user.
Writes submit through ``brain.write.unit``; this module keeps the shared check and results.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from brain.agency import rules
from brain.history.changelog import Change, FileChange
from brain.index.store import Index
from brain.kernel.types import Registry, TypeDef
from brain.write.migration_links import guard_links
from brain.write.queue import Proposal


class PolicyRefusal(PermissionError):
    """The operation is owner-only for this type."""


@dataclass
class Submission:
    change: Change | None = None
    proposal: Proposal | None = None


def assess(
    index: Index,
    *,
    op: str,
    by: str,
    files: list[FileChange],
    details: dict[str, Any],
    typedef: TypeDef | None = None,
    registry: Registry | None = None,
) -> tuple[bool, int | None, set[str]]:
    """Refuse, or say whether the change needs review; the rules live in ``agency.rules``."""
    if details.get("migration") == "information-only":
        guard_links(index, registry, files)
    verdict = rules.check(
        index, op=op, by=by, files=files, details=details, typedef=typedef, registry=registry
    )
    return verdict.review, verdict.level, verdict.areas
