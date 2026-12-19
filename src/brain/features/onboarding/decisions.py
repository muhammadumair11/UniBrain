"""The owner's onboarding decisions: resolving an item, the privacy profile, and finishing."""

from typing import Any, Literal

from brain.agency import policy, safeguards
from brain.app.command import command
from brain.app.session import Session
from brain.features.common import handlers
from brain.history import changelog
from brain.kernel.envelope import Envelope, response
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.onboarding import checklist, choices, gate


@command(
    "onboarding_decide",
    "Resolve a setup choice (owner).",
    "onboarding_decide profile:name --decision confirmed",
    requires_confirmation=True,
)
def onboarding_decide(
    session: Session, item: str, *, decision: Literal["confirmed", "declined", "not-applicable"]
) -> Envelope:
    if not session.owner and not session.consented():
        raise policy.PolicyError("Confirm this onboarding choice in chat.")
    pending = checklist.open_items(checklist.progress(session.index, session.registry))
    row = next((row for row in pending if row["id"] == item), None)
    if row is None:
        raise ValueError("Choose an unfinished item ID from onboarding.")
    elif decision == "confirmed":
        _check_confirmable(session, row)
    elif row["required"]:
        raise ValueError("This configuration item is required and cannot be skipped.")
    change = choices.save_decision(
        session.root, item, decision, by=session.actor, consent=session.current().consent
    )
    return response(gate.status(session.root, index=session.index), change_id=change)


def _check_confirmable(session: Session, row: dict[str, Any]) -> None:
    """Raise unless the item's setting is in place so confirming it is truthful."""
    if row["template"] == "file":
        if not (session.root / row["rule"]).is_file():
            raise ValueError("Configure this setting before confirming it.")
    elif row["template"] == "preset":
        from brain.agency import presets

        if presets.current(session.root) is None:
            raise ValueError(
                "The settings match no preset. Propose one with permissions preset NAME."
            )
    elif row["template"] == "self setup":
        values = policy.settings(session.root, "self")
        if not all(type(values.get(feature)) is bool for feature in safeguards.FEATURES):
            raise ValueError("Choose enable or disable for every reflection feature first.")
    else:
        raise ValueError("Record the answer through the engine; confirmation cannot replace it.")


@command(
    "onboarding_privacy",
    "Choose setup privacy (AI requests wait for user confirmation).",
    "onboarding_privacy strict",
)
def onboarding_privacy(
    session: Session, profile: Literal["open", "standard", "strict"]
) -> Envelope:
    if not session.owner:
        return handlers.configuration_propose(
            session, {"privacy": {"profile": profile}}, reason="Change the privacy profile"
        )
    with vault_lock(session.root, by=session.actor):
        path = "_brain/privacy.yaml"
        previous = fileio.read_text(session.root, path)
        change = changelog.apply_changes(
            session.root,
            op="onboarding_privacy",
            by=session.actor,
            files=[changelog.FileChange(path, previous, f"profile: {profile}\n")],
            consent=session.current().consent,
        )
    return response({"profile": profile}, change_id=change.id)


@command(
    "onboarding_finish",
    "Finish verified onboarding (owner).",
    "onboarding_finish",
    requires_confirmation=True,
)
def onboarding_finish(session: Session) -> Envelope:
    if not session.owner and not session.consented():
        raise policy.PolicyError("Confirm finishing onboarding in chat.")
    state = gate.status(session.root, index=session.index)
    if state["stage"] not in {"finish", "ready"}:
        return gate.rejection(state)
    change = choices.save_decision(
        session.root, "finished", "confirmed", by=session.actor, consent=session.current().consent
    )
    return response(gate.status(session.root, index=session.index), change_id=change)
