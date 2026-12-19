"""The request context: who acts, in which role and session state, with which consent.

It replaces the hidden ``ContextVar`` state that used to carry the role, the permission runtime,
operation previews and chat consent. The command bus builds one per call from the session and
passes it on explicitly; nested calls inherit the outer call's task identifiers and consent.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from brain.kernel.policy import OWNER, is_ai

# Details a write is stamped with when the call runs inside a task or carries a purpose.
STAMPED = ("operation_id", "action_id", "purpose", "method_digest")


@dataclass(frozen=True)
class Consent:
    """An exact chat decision the user made, valid only for the call that carries it."""

    actor: str
    target: str
    confirmation: str


@dataclass(frozen=True)
class RequestContext:
    actor: str
    role: str | None = None
    session_id: str | None = None
    task_id: str | None = None
    draft: bool = False
    paused: bool = False
    purpose: str | None = None
    operation_id: str | None = None
    action_id: str | None = None
    method_digest: str | None = None
    consent: Consent | None = None
    # Set only while the operations planner previews a task: writes are collected, not applied.
    preview: list[dict[str, Any]] | None = None
    information_only: bool = False
    copy_digest: str | None = None

    @property
    def owner(self) -> bool:
        return self.actor == OWNER

    @property
    def ai(self) -> bool:
        return is_ai(self.actor)

    @property
    def staged(self) -> bool:
        """A drafting or paused AI session turns every write into a chat proposal."""
        return self.ai and (self.draft or self.paused)

    def consented(self, actor: str | None = None) -> bool:
        return self.consent is not None and (actor is None or self.consent.actor == actor)

    def stamps(self) -> dict[str, Any]:
        stamps = {key: value for key in STAMPED if (value := getattr(self, key)) is not None}
        if self.information_only:
            stamps["migration"] = "information-only"
        return stamps

    def with_(self, **changes: Any) -> RequestContext:
        return replace(self, **changes)
