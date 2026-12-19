"""The setup flow: ten steps from a bare computer to a vault ready for onboarding."""

from typing import Any

from brain.kernel.blocks.steps import Flow
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.steps.client_connect import ClientConnect
from brain.onboarding.setup.steps.doctor import Doctor
from brain.onboarding.setup.steps.environment import Environment
from brain.onboarding.setup.steps.handoff import START, Handoff
from brain.onboarding.setup.steps.identity import Identity
from brain.onboarding.setup.steps.master_password import MasterPassword
from brain.onboarding.setup.steps.obsidian_install import ObsidianInstall
from brain.onboarding.setup.steps.vault_choice import VaultChoice
from brain.onboarding.setup.steps.vault_discovery import VaultDiscovery
from brain.onboarding.setup.steps.vault_setup import VaultSetup

SETUP: Flow[Env] = Flow(
    (
        Environment(),
        ObsidianInstall(),
        VaultDiscovery(),
        VaultChoice(),
        VaultSetup(),
        Identity(),
        MasterPassword(),
        ClientConnect(),
        Doctor(),
        Handoff(),
    ),
    defer_probes=frozenset({"doctor", "handoff"}),
    repair="Run `unibrain manage_status` to identify the problem before planning a repair.",
)


def status(env: Env) -> dict[str, Any]:
    """Every step's state and facts, and the one action that moves setup on. Changes nothing."""
    report = SETUP.report(env).as_dict()
    if report["complete"]:
        report["next_step"], report["next_action"] = "onboarding", START
    return report
