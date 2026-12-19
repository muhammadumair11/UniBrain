"""Choose how much onboarding asks now (quick or full track), and reopen a section later."""

from typing import Literal

from brain.agency import policy
from brain.app.command import command
from brain.app.session import Session
from brain.kernel.envelope import Envelope, failure, response
from brain.onboarding import checklist, choices, gate, recipe


@command(
    "onboarding_track",
    "Choose the quick track (required items only) or the full track (owner).",
    "onboarding_track quick",
    requires_confirmation=True,
)
def onboarding_track(session: Session, track: Literal["quick", "full"]) -> Envelope:
    """Quick leaves optional items for later; the CV step and required items are still asked."""
    if not session.owner and not session.consented():
        raise policy.PolicyError("Confirm the onboarding track in chat.")
    if choices.decisions(session.root).get("finished") == "confirmed":
        return failure(
            "onboarding-complete",
            "Onboarding is finished, so the track no longer applies.",
            "Use onboarding_revisit SECTION to answer items that were left for later.",
        )
    change = choices.save_decision(
        session.root, checklist.TRACK, track, by=session.actor, consent=session.current().consent
    )
    return response(gate.status(session.root, index=session.index), change_id=change)


@command(
    "onboarding_revisit",
    "Reopen an onboarding section to answer items that were declined or left for later.",
    "onboarding_revisit goals",
)
def onboarding_revisit(session: Session, section: str, *, done: bool = False) -> Envelope:
    """Reopening never locks the vault: the items stay resolved until a record answers them."""
    known = [entry.id for entry in recipe.load().sections]
    if section not in known:
        return failure(
            "onboarding-scope",
            f"Unknown onboarding section: {section}.",
            "Choose one of: " + ", ".join(known) + ".",
        )
    change = choices.save_decision(
        session.root,
        checklist.REVISIT + section,
        "closed" if done else "open",
        by=session.actor,
        consent=session.current().consent,
    )
    return response(gate.status(session.root, index=session.index), change_id=change)
