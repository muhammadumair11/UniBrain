"""One write transaction: lock, judge the change by the policy rules, then apply or propose it.

Every typed write (create, edit, capture, CV import, task execution) submits through a unit of
work bound to the request context, so the role, session state, task identifiers and consent
reach the policy and the change log explicitly. ``DryRunUnitOfWork`` judges the same way but
only records what would happen, for previewing a task before it runs.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from brain.agency import permissions, policy, rules
from brain.history.changelog import FileChange, apply_changes
from brain.index.store import Index
from brain.kernel.context import RequestContext
from brain.kernel.io.lock import vault_lock
from brain.kernel.policy import is_ai
from brain.kernel.types import Registry, TypeDef
from brain.write.gateway import PolicyRefusal, Submission, assess
from brain.write.queue import Proposal, propose


class UnitOfWork:
    def __init__(self, index: Index, context: RequestContext) -> None:
        self.index = index
        """The command's index handle: writes read the catalog through it."""
        self.root = index.root
        self.context = context

    def submit(  # noqa: PLR0913
        self,
        typedef: TypeDef,
        *,
        registry: Registry | None = None,
        op: str,
        by: str,
        files: list[FileChange],
        note_id: str | None,
        details: dict[str, Any],
        summary: str,
        now: dt.datetime | None = None,
        force_review: bool = False,
    ) -> Submission:
        root, context = self.root, self.context
        with vault_lock(root, by=by):
            if context.information_only:
                details = {**details, **context.stamps()}
            if context.role:
                details = {**details, "role": context.role}
            try:
                review, level, areas = assess(
                    self.index,
                    op=op,
                    by=by,
                    files=files,
                    details=details,
                    typedef=typedef,
                    registry=registry,
                )
            except policy.PolicyError as exc:
                raise PolicyRefusal(str(exc)) from exc
            if is_ai(by):
                details = {
                    **details,
                    "areas": sorted(areas),
                    "operation": policy.ALIASES.get(op, op),
                }
            details = {**details, **context.stamps()}
            if level is not None:
                details["delegation_level"] = level
            review, force_review, details = rules.route(
                root,
                op=op,
                by=by,
                files=files,
                details=details,
                review=review,
                force_review=force_review,
                context=context,
            )
            planned = {
                "op": op,
                "files": files,
                "details": details,
                "summary": summary,
                "note_id": note_id,
                "type": typedef.name,
                "force_review": force_review,
            }
            return self._finish(planned, by, review or force_review, now)

    def _finish(
        self, planned: dict[str, Any], by: str, review: bool, now: dt.datetime | None
    ) -> Submission:
        fields = {key: planned[key] for key in ("op", "files", "note_id", "details")}
        if review:
            proposal = propose(
                self.root,
                **fields,
                by=by,
                summary=planned["summary"],
                now=now,
                context=self.context,
            )
            return Submission(proposal=proposal)
        change = apply_changes(self.root, **fields, by=by, now=now, consent=self.context.consent)
        return Submission(change=change)


class DryRunUnitOfWork(UnitOfWork):
    """Judges every write exactly like a real unit, then records it instead of applying it."""

    def __init__(self, index: Index, context: RequestContext, planned: list[dict[str, Any]]):
        super().__init__(index, context)
        self.planned = planned

    def _finish(
        self, planned: dict[str, Any], by: str, review: bool, now: dt.datetime | None
    ) -> Submission:
        mode = "automatic"
        if review:
            moment = dt.datetime.now(dt.UTC)
            mode = permissions.prepare(
                self.root,
                planned["op"],
                planned["files"],
                planned["details"],
                moment,
                session_id=self.context.session_id,
            )["mode"]
        order = ("op", "files", "details", "summary", "note_id", "mode", "type", "force_review")
        self.planned.append({key: {**planned, "mode": mode}[key] for key in order})
        return Submission(
            proposal=Proposal(
                id="preview",
                created=dt.datetime.now(dt.UTC).isoformat(),
                by=by,
                op=planned["op"],
                note_id=planned["note_id"],
                files=planned["files"],
                details=planned["details"],
                summary=planned["summary"],
            )
        )


def unit_for(index: Index, context: RequestContext) -> UnitOfWork:
    if context.preview is not None:
        return DryRunUnitOfWork(index, context, context.preview)
    return UnitOfWork(index, context)
