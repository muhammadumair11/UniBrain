"""What every owner operation shares: the connected vault, consent and a cancelled result."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from brain.kernel.context import Consent
from brain.onboarding import vault
from brain.onboarding.setup.env import Env

CHAT = Consent("chat", "manage", "decided in chat")  # the decision packet holds the owner's words


def _vault(env: Env) -> Path:
    root = env.bound_vault()
    if root is None or not (root / vault.MANIFEST).is_file():
        raise ValueError("No usable vault is connected. Run `unibrain manage_status`.")
    return root


def _cancelled(what: str) -> dict[str, Any]:
    return {"status": "cancelled", "applied": False, "next_action": f"Nothing was {what}."}
