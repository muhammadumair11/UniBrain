"""The state one client conversation carries between commands."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from brain.index.store import Index
from brain.kernel.access.visibility import LOCKED, Access
from brain.kernel.context import Consent, RequestContext
from brain.kernel.envelope import Envelope
from brain.kernel.types import Registry
from brain.kernel.types.resolve import load_registry
from brain.secrets.session_access import ConfidentialGrant
from brain.write import queue

if TYPE_CHECKING:
    from brain.write.unit import UnitOfWork


@dataclass
class Session:
    root: Path
    actor: str
    persistent: bool = False
    started: bool = False
    access: Access = LOCKED
    role: str | None = None
    mode: str = "normal"
    recall: set[str] = field(default_factory=set)
    confidential: ConfidentialGrant = field(default_factory=ConfidentialGrant)
    garden_remaining: int | None = None
    garden_receipts: list[str] = field(default_factory=list)
    permission_session: str = field(default_factory=lambda: uuid4().hex)
    # A one-shot CLI may need to hand off a pending decision. Its external
    # continuation ID is distinct from the permission scope shown in the review.
    cli_resume: str | None = None
    permission_task: str | None = None
    permission_draft: bool = False
    permission_paused: bool = False
    permission_purpose: str | None = None
    _types: Registry | None = field(default=None, init=False)
    # The context of the call in progress; the bus sets it and restores the outer one after.
    context: RequestContext | None = field(default=None, init=False, repr=False, compare=False)
    # How nested commands run: the bus hands itself over when it runs this session's first call.
    dispatcher: Callable[[Session, str, dict[str, Any]], Envelope] | None = field(
        default=None, init=False, repr=False, compare=False
    )
    # The index handle of the call in progress; the pipeline opens a new one for every call.
    _index: Index | None = field(default=None, init=False, repr=False, compare=False)
    # One call at a time per session, so a call's context and consent never leak to another.
    calls: threading.RLock = field(
        default_factory=threading.RLock, init=False, repr=False, compare=False
    )

    @property
    def registry(self) -> Registry:
        self._types = load_registry(self.root)
        return self._types

    @property
    def owner(self) -> bool:
        return self.actor == queue.OWNER

    def call_context(self) -> RequestContext:
        """This call's context: the session's state over anything the outer call set."""
        outer = self.context or RequestContext(self.actor)
        return outer.with_(
            actor=self.actor,
            information_only=self.mode == "migration",
            role=None if self.owner else self.role,
            session_id=self.permission_session if self.persistent or self.cli_resume else None,
            task_id=self.permission_task,
            draft=self.permission_draft,
            paused=self.permission_paused,
            purpose=self.permission_purpose or outer.purpose,
        )

    def current(self) -> RequestContext:
        """The context of the call in progress, or a fresh one outside the bus."""
        return self.context or self.call_context()

    @contextmanager
    def scoped(self, context: RequestContext) -> Iterator[RequestContext]:
        with self.calls:
            previous, self.context = self.context, context
            try:
                yield context
            finally:
                self.context = previous

    def consenting(self, target: str, confirmation: str) -> RequestContext:
        """A context carrying the user's exact chat decision, for ``scoped`` only."""
        return self.current().with_(consent=Consent(self.actor, target, confirmation))

    def consented(self) -> bool:
        return self.current().consented(self.actor)

    def dispatch(self, name: str, arguments: dict[str, Any]) -> Envelope:
        """Run a nested command for this session, inside the current call's context.

        Nested commands pass through the same pipeline as any other call. Outside a call there is
        no dispatcher, and this refuses rather than running the command unchecked.
        """
        if self.dispatcher is None:
            raise RuntimeError("Nested commands run only inside a command call.")
        return self.dispatcher(self, name, arguments)

    @property
    def index(self) -> Index:
        """This call's index handle: refreshed at most once during the call."""
        if self._index is None:
            raise RuntimeError("The index handle exists only inside a command call.")
        return self._index

    @contextmanager
    def indexing(self) -> Iterator[Index]:
        """Give one call its own index handle, and restore the outer call's afterwards."""
        previous, self._index = self._index, Index(self.root)
        try:
            yield self._index
        finally:
            self._index = previous

    def unit(self) -> UnitOfWork:
        """The unit of work for this call's writes; a dry run while a task is previewed."""
        from brain.write.unit import unit_for

        return unit_for(self.index, self.current())
