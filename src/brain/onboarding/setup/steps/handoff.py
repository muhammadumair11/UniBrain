"""Step 11: setup is finished when the setup gate lets onboarding start (or all is ready)."""

from collections.abc import Mapping
from typing import Any

from brain.kernel.blocks.steps import Assessment, State
from brain.onboarding import gate
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.steps._common import vault

OPEN = frozenset({"onboarding", "ready"})
START = (
    "Setup is complete. Run `unibrain onboarding` and continue in chat: first ask for the "
    "owner's CV or an explicit skip, then one question at a time. Never ask for passwords in chat."
)


class Handoff:
    id = "handoff"
    title = "Start onboarding"
    requires = (
        "vault-setup",
        "identity",
        "master-password",
        "client-connect",
        "doctor",
    )

    def probe(self, env: Env) -> dict[str, Any]:
        root = vault(env)
        progress = gate.stage(root, index=None, env=env) if root is not None else {}
        return {"stage": progress.get("stage"), "gate_action": progress.get("next_action")}

    def verify(self, facts: Mapping[str, Any]) -> bool:
        return facts["stage"] in OPEN

    def assess(self, facts: Mapping[str, Any], choices: Mapping[str, Any]) -> Assessment:
        return Assessment(
            State.BLOCKED,
            f"The setup gate is at stage {facts['stage']!r}.",
            facts.get("gate_action") or "Run `unibrain setup_status` again.",
        )
