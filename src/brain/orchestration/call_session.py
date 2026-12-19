"""What orchestration needs from a client session, as a type the checker can verify.

Orchestration sits below the app layer, so it cannot import ``brain.app.session.Session``.
This protocol names the parts it uses; the app's ``Session`` satisfies it as it is.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, Protocol

from brain.index.store import Index
from brain.kernel.access.visibility import Access
from brain.kernel.context import RequestContext
from brain.kernel.envelope import Envelope
from brain.kernel.types import Registry


class CallSession(Protocol):
    root: Path
    actor: str
    persistent: bool
    access: Access
    role: str | None
    permission_session: str

    @property
    def registry(self) -> Registry: ...

    @property
    def owner(self) -> bool: ...

    @property
    def index(self) -> Index: ...

    def current(self) -> RequestContext: ...

    def scoped(self, context: RequestContext) -> AbstractContextManager[RequestContext]: ...

    def consenting(self, target: str, confirmation: str) -> RequestContext: ...

    def dispatch(self, name: str, arguments: dict[str, Any]) -> Envelope: ...
