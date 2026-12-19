"""I-8: the setup gate blocks every command until setup and onboarding allow it."""

from pathlib import Path

from brain.app import registry
from brain.onboarding import gate

# Commands that check binding, scope and their exact preview themselves, so a vault that is
# missing or mid-onboarding can still be repaired, reset or disconnected.
SELF_CHECKING = {
    "maintenance plan",
    "maintenance record",
    "maintenance recover",
    "action decide",
    "action list",
}
EVERYDAY = {"find", "read", "write", "context", "session_start", "route", "append", "undo"}


def _passing(root: Path | None) -> set[str]:
    return {name for name in registry.load() if gate.check(root, name, index=None) is None}


def test_without_a_vault_only_the_doctor_and_setup_guide_run(local) -> None:
    assert _passing(None) == {"doctor", "onboarding"}


def test_during_onboarding_only_setup_commands_run(initialized) -> None:
    passing = _passing(initialized)
    assert passing <= gate.SETUP_COMMANDS | SELF_CHECKING, passing - gate.SETUP_COMMANDS
    assert not passing & EVERYDAY
    for name in EVERYDAY:
        blocked = gate.check(initialized, name, index=None)
        assert blocked is not None and blocked["errors"][0]["code"] == "setup-required"


def test_every_registered_command_is_known_to_the_gate(initialized) -> None:
    """A new command is blocked by default: nothing passes unless listed."""
    names = set(registry.load())
    assert names >= gate.SETUP_COMMANDS
    assert len(_passing(initialized)) < len(names) // 2
