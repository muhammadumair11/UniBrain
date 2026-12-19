"""Small helpers the setup steps share."""

from pathlib import Path

from brain.onboarding.setup.env import Env

PLAN_VAULT = (
    "Ask the owner where the vault should live (a new folder, or one of the vaults found) and "
    "their name, then run `unibrain setup_plan vault-setup --folder PATH --name NAME`."
)


def vault(env: Env) -> Path | None:
    """The bound vault folder, or None before setup binds one."""
    return env.bound_vault()
