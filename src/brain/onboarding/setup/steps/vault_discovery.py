"""Step 3: which Obsidian vaults already exist on this computer?"""

from collections.abc import Mapping
from typing import Any

from brain.kernel.blocks.steps import Assessment, State
from brain.onboarding.setup.discovery import vaults
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.steps._common import vault


class VaultDiscovery:
    id = "vault-discovery"
    title = "Find existing vaults"
    requires = ("environment",)

    def probe(self, env: Env) -> dict[str, Any]:
        return {"vaults": vaults(env, vault(env))}

    def verify(self, facts: Mapping[str, Any]) -> bool:
        return "vaults" in facts  # looking is the whole step; finding none is a result too

    def assess(self, facts: Mapping[str, Any], choices: Mapping[str, Any]) -> Assessment:
        return Assessment(State.READY, "Look for existing vaults.", "Check setup again.")
