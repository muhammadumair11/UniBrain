"""Step 7: the master password, typed only into a private prompt, never into chat."""

from collections.abc import Mapping
from typing import Any

from brain.kernel.blocks.steps import Assessment, State
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.steps._common import vault
from brain.secrets.store import CONFIG


class MasterPassword:
    id = "master-password"
    title = "Set the master password"
    requires = ("vault-setup",)

    def probe(self, env: Env) -> dict[str, Any]:
        root = vault(env)
        return {"set": root is not None and (root / CONFIG).is_file()}

    def verify(self, facts: Mapping[str, Any]) -> bool:
        return bool(facts["set"])

    def assess(self, facts: Mapping[str, Any], choices: Mapping[str, Any]) -> Assessment:
        return Assessment(
            State.NEEDS_OWNER,
            "The master password is not set. The owner types it privately, never in chat.",
            "Run `unibrain setup_apply master-password`: it opens a private window where the "
            "owner types the password. Never ask for the password in chat.",
        )
