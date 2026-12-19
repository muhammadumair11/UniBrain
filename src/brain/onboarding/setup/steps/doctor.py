"""Step 10: health checks on the vault. Read-only; only problems block, warnings are listed."""

from collections.abc import Mapping
from typing import Any

from brain.kernel.blocks.steps import Assessment, State
from brain.onboarding.setup import health
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.steps._common import vault


class Doctor:
    id = "doctor"
    title = "Run health checks"
    requires = ("vault-setup", "identity", "master-password", "client-connect")

    def probe(self, env: Env) -> dict[str, Any]:
        root = vault(env)
        findings = health.vault(root, env, cached_only=True) if root is not None else []
        return {
            "checked": root is not None,
            "problems": [f.__dict__ for f in findings if f.status == "problem"],
            "warnings": [f.__dict__ for f in findings if f.status == "warning"],
        }

    def verify(self, facts: Mapping[str, Any]) -> bool:
        return bool(facts["checked"]) and not facts["problems"]

    def assess(self, facts: Mapping[str, Any], choices: Mapping[str, Any]) -> Assessment:
        listed = "; ".join(f"{p['detail']} {p['fix']}".strip() for p in facts["problems"])
        return Assessment(
            State.NEEDS_OWNER,
            f"Health checks found problems: {listed}",
            f"{listed} Then run `unibrain setup_status` again.",
        )
