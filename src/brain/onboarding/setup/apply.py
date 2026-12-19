"""Setup steps that need no chat packet: the owner's name and the master password.

Each acts only on the bound vault, does one thing and reports what ``setup_status`` will show.
The name is the owner's own answer; the password never leaves this process.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from brain.kernel.io import fileio
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.steps.identity import OWNER_FILE
from brain.secrets import store as secret_store

NEXT = "Run `unibrain setup_status` for the next step."


def _vault(env: Env) -> Path:
    root = env.bound_vault()
    if root is None or not (root / "_brain/manifest.json").is_file():
        raise ValueError("Set up the vault first: plan it with `unibrain setup_plan vault-setup`.")
    return root


def record_identity(root: Path, name: str) -> None:
    """Record the owner's name on a vault that has none; the CLI and the wizard both use it."""
    clean = name.strip()
    if not clean or len(clean) > 200 or not clean.isprintable():
        raise ValueError("Give the owner's name as a short, single line.")
    if fileio.read_text(root, OWNER_FILE) is not None:
        raise ValueError("The owner's name is already recorded; change it in onboarding.")
    fileio.write_new(root, OWNER_FILE, json.dumps({"name": clean}) + "\n")


def identity(env: Env, name: str) -> dict[str, Any]:
    """Record the owner's name when the vault has none (as after a full reset)."""
    record_identity(_vault(env), name)
    return {"recorded": True, "next_action": NEXT}


def master_password(env: Env) -> dict[str, Any]:
    """Ask privately for a new master password and set it; the AI sees only the outcome."""
    root = _vault(env)
    if (root / secret_store.CONFIG).is_file():
        raise ValueError("A master password is already set for this vault.")
    password = env.new_password(root)
    if password is None:
        return {"set": False, "cancelled": True, "next_action": "Ask the owner to try again."}
    secret_store.initialize(root, password)
    return {"set": True, "next_action": NEXT}
