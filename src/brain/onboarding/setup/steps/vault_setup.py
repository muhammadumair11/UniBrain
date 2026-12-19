"""Step 5: create the vault, or add UniBrain to an existing one."""

from collections.abc import Mapping
from typing import Any

from brain.kernel.blocks.steps import Assessment, State
from brain.onboarding.setup.discovery import MANIFEST
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.steps._common import PLAN_VAULT, vault


class VaultSetup:
    id = "vault-setup"
    title = "Create or adopt the vault"
    requires = ("obsidian-install", "vault-choice")

    def probe(self, env: Env) -> dict[str, Any]:
        root = vault(env)
        return {
            "manifest": root is not None and (root / MANIFEST).is_file(),
            "obsidian_folder": root is not None and (root / ".obsidian").is_dir(),
        }

    def verify(self, facts: Mapping[str, Any]) -> bool:
        return bool(facts["manifest"] and facts["obsidian_folder"])

    def assess(self, facts: Mapping[str, Any], choices: Mapping[str, Any]) -> Assessment:
        return Assessment(
            State.NEEDS_CHOICE, "The chosen folder is not a UniBrain vault yet.", PLAN_VAULT
        )
