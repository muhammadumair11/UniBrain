"""Bind this installation to its one vault, writing only through ``Env``."""

import json
from pathlib import Path

from brain.onboarding.setup.discovery import MANIFEST
from brain.onboarding.setup.env import Env


def bind(env: Env, root: Path, *, replace: bool = False) -> None:
    """Record ``root`` as this installation's vault.

    A different existing binding is kept unless ``replace``, which only the owner's wizard
    passes after they typed REBIND; the AI setup commands never do.
    """
    if not (root / MANIFEST).is_file() or not (root / ".obsidian").is_dir():
        raise ValueError("Choose an initialized UniBrain Obsidian vault.")
    manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("version") != 1:
        raise ValueError("The vault manifest is invalid.")
    existing = env.bound_vault()
    if existing is not None and existing != root.resolve() and not replace:
        raise ValueError("This installation already has a vault; the owner moves it with --rebind.")
    env.write_settings({"vault": str(root.resolve())})
