"""Step 4: where will the one UniBrain vault live?"""

from collections.abc import Mapping
from typing import Any

from brain.kernel.blocks.steps import Assessment, State
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.steps._common import PLAN_VAULT, vault


class VaultChoice:
    id = "vault-choice"
    title = "Choose the vault folder"
    requires = ("vault-discovery",)

    def probe(self, env: Env) -> dict[str, Any]:
        bound = vault(env)
        return {"vault": str(bound) if bound else None}

    def verify(self, facts: Mapping[str, Any]) -> bool:
        return facts["vault"] is not None

    def assess(self, facts: Mapping[str, Any], choices: Mapping[str, Any]) -> Assessment:
        return Assessment(
            State.NEEDS_CHOICE,
            "Choose a new folder, or an existing Obsidian vault to adopt "
            "(see the vaults found in the previous step).",
            PLAN_VAULT,
        )
