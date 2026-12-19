"""Step 1: can UniBrain run on this machine?"""

import shutil
from collections.abc import Mapping
from typing import Any

from brain.kernel.blocks.steps import Assessment, State
from brain.onboarding.setup.env import SUPPORTED, Env
from brain.onboarding.setup.platforms import for_env

MIN_PYTHON = (3, 12)


class Environment:
    id = "environment"
    title = "Check this computer"
    requires: tuple[str, ...] = ()

    def probe(self, env: Env) -> dict[str, Any]:
        documents = for_env(env).documents(env)
        return {
            "os": env.platform,
            "supported": env.platform in SUPPORTED,
            "python": ".".join(str(n) for n in env.python),
            "python_ok": tuple(env.python[:2]) >= MIN_PYTHON,
            "uv": env.which("uv") is not None,
            "home": str(env.home),
            "documents": str(documents) if documents.is_dir() else None,
            "free_gb": round(shutil.disk_usage(env.home).free / 1e9, 1),
        }

    def verify(self, facts: Mapping[str, Any]) -> bool:
        return bool(facts["supported"] and facts["python_ok"])

    def assess(self, facts: Mapping[str, Any], choices: Mapping[str, Any]) -> Assessment:
        return Assessment(
            State.NEEDS_OWNER,
            "UniBrain runs on macOS, Windows and Linux with Python 3.12 or newer.",
            "Ask the owner to run ./setup.command (macOS, Linux) or setup.cmd (Windows).",
        )
