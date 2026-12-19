"""Commands that guide onboarding answers: progress, the CV step, and records that answer items."""

from typing import Any, Literal

from brain.agency import configuration
from brain.app.command import command
from brain.app.session import Session
from brain.features.common import handlers
from brain.kernel.envelope import Envelope, failure, response
from brain.kernel.notes.catalog import (
    Catalog,
)
from brain.onboarding import checklist, cv_intake, gate, recipe
from brain.read import reader


@command("onboarding", "Show progress through the setup recipe.", "onboarding")
def onboarding(session: Session) -> Envelope:
    from brain.agency.permissions import contract

    return response(
        {
            **gate.status(session.root, index=session.index),
            "configuration_review": configuration.contract(),
            "permission_review": contract(),
        }
    )


@command(
    "onboarding_cv",
    "First step: propose CV-derived facts for review, or record an explicit skip.",
    "onboarding_cv declined",
)
def onboarding_cv(
    session: Session,
    decision: Literal["provided", "declined"],
    *,
    source_name: str | None = None,
    source_text: str | None = None,
    records: list[dict[str, Any]] | None = None,
    excerpts: list[str] | None = None,
) -> Envelope:
    """Record the CV choice or propose evidence-backed onboarding facts from its readable text."""
    if gate.status(session.root, index=session.index).get("ready"):
        return failure(
            "onboarding-complete",
            "CV intake belongs to initial onboarding.",
            "Use normal capture tools for later CV updates.",
        )
    data = cv_intake.intake(
        session.unit(),
        session.registry,
        by=session.actor,
        decision=decision,
        source_name=source_name,
        source_text=source_text,
        records=records or [],
        excerpts=excerpts or [],
    )
    return response(data, change_id=data.get("change_id"))


@command(
    "onboarding_submit",
    "Answer a pending setup item with a record.",
    'onboarding_submit \'{"type":"note"}\'',
)
def onboarding_submit(session: Session, content: str | dict[str, Any]) -> Envelope:
    """Create only a record that answers an outstanding onboarding item."""
    from brain.kernel.notes.record import from_input

    record = from_input(content)
    pending = checklist.open_items(checklist.progress(session.index, session.registry))
    if not any(
        record.type_name == item["template"]
        and recipe.matches(record.fields, item["rule"], item["expected"])
        for item in pending
    ):
        return failure(
            "onboarding-scope",
            "This record does not answer an unfinished setup item.",
            "Call onboarding and use its pending item template and fields.",
        )
    return handlers.write(session, content)


@command(
    "onboarding_edit",
    "Edit a pending setup field.",
    'onboarding_edit "My profile" timezone \'"Asia/Karachi"\'',
)
def onboarding_edit(session: Session, ref: str, name: str, value: Any) -> Envelope:
    """Edit a field needed by an outstanding onboarding item, retaining write policy."""
    target = reader.read_note(session.index, session.registry, ref)
    if not target.ok or target.withheld:
        return failure("onboarding-scope", "Setup record unavailable.", "Check the note reference.")
    # Catalog provides the record type without bypassing the reader's visibility check.
    catalog = Catalog.scan(session.root)
    entry = next((entry for entry in catalog.notes() if entry.path == target.path), None)
    pending = checklist.open_items(checklist.progress(session.index, session.registry))
    if entry is None or not any(
        entry.type == item["template"] and name in item["rule"].split("+") for item in pending
    ):
        return failure(
            "onboarding-scope",
            "This field is outside unfinished onboarding.",
            "Call onboarding for the required fields.",
        )
    return handlers.update_field(session, ref, name, value)
