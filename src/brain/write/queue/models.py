"""Proposal records, their statuses and the review error."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from brain.history.changelog import FileChange
from brain.kernel.errors import BrainError

QUEUE_FOLDER = "_brain/queue"


class ProposalStatus(Enum):
    PENDING = "pending"
    APPLIED = "applied"
    REJECTED = "rejected"
    STALE = "stale"
    CANCELLED = "cancelled"
    SUPERSEDED = "superseded"
    EXPIRED = "expired"


class ReviewError(BrainError, PermissionError):
    code = "review"
    fix = "Run review list to check the current status."


@dataclass
class Proposal:
    id: str
    created: str
    by: str
    op: str
    note_id: str | None
    files: list[FileChange]
    details: dict[str, Any] = field(default_factory=dict)
    summary: str = ""
    status: ProposalStatus = ProposalStatus.PENDING
    decided_by: str | None = None
    decided_at: str | None = None
    reason: str | None = None
    change_id: str | None = None
    review: dict[str, Any] = field(default_factory=dict)

    @property
    def primary_path(self) -> str:
        created = [f.path for f in self.files if f.before is None]
        return created[0] if created else self.files[0].path
