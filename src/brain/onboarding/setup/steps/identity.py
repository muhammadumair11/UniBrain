"""Step 6: the owner's name."""

import json
from collections.abc import Mapping
from typing import Any

from brain.kernel.blocks.steps import Assessment, State
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.steps._common import vault

OWNER_FILE = "_brain/owner.json"


class Identity:
    id = "identity"
    title = "Record the owner's name"
    requires = ("vault-setup",)

    def probe(self, env: Env) -> dict[str, Any]:
        root = vault(env)
        path = root / OWNER_FILE if root else None
        data = json.loads(path.read_text(encoding="utf-8")) if path and path.is_file() else {}
        name = data.get("name") if isinstance(data, dict) else None
        return {"recorded": isinstance(name, str) and bool(name.strip())}

    def verify(self, facts: Mapping[str, Any]) -> bool:
        return bool(facts["recorded"])

    def assess(self, facts: Mapping[str, Any], choices: Mapping[str, Any]) -> Assessment:
        return Assessment(
            State.NEEDS_CHOICE,
            "The owner's name is not recorded.",
            "Ask the owner for their name, then run `unibrain setup_apply identity --name NAME`.",
        )
