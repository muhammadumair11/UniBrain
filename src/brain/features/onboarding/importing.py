"""Import onboarding facts from a LinkedIn export, "about me" text, or existing vault notes."""

from typing import Any, Literal

from brain.app.command import command
from brain.app.session import Session
from brain.kernel.envelope import Envelope, response
from brain.onboarding import imports


@command(
    "onboarding_import",
    "Propose onboarding facts from a LinkedIn export, 'about me' text or vault notes.",
    "onboarding_import about-me --source-name 'In my words' --source-text '...'",
)
def onboarding_import(
    session: Session,
    kind: Literal["linkedin", "about-me", "vault-notes"],
    *,
    source_name: str,
    records: list[dict[str, Any]],
    excerpts: list[str],
    source_text: str | None = None,
    notes: list[str] | None = None,
) -> Envelope:
    """Each record answers an open onboarding item and quotes an exact excerpt from the source.

    For vault-notes, name the notes in ``notes``; the engine reads them itself.
    """
    data = imports.run(
        session.unit(),
        session.registry,
        by=session.actor,
        kind=kind,
        source_name=source_name,
        source_text=source_text,
        notes=notes or [],
        records=records,
        excerpts=excerpts,
        access=session.access,
    )
    return response(data, change_id=data.get("change_id"))
