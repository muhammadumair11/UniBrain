"""Owner-only repairs used by the setup wizard: damaged settings or decisions, a full reset.

These run only after the owner typed the matching confirmation at their own terminal; the AI
setup commands never reach them.
"""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

from brain.history.changelog import FileChange, apply_changes
from brain.kernel.io import fileio
from brain.onboarding import choices
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.steps.identity import OWNER_FILE
from brain.secrets import store as secret_store


def settings(env: Env) -> None:
    """Keep a backup of damaged installation settings, then start them afresh."""
    path = env.settings
    raw = path.read_text(encoding="utf-8")
    fileio.write_new(path.parent, f"{path.name}.unibrain-backup-{uuid4().hex}", raw)
    fileio.replace(path.parent, path.name, '{"version": 1}\n')


def decisions_damaged(root: Path) -> bool:
    try:
        choices.decisions(root)
    except (ValueError, TypeError):
        return True
    return False


def decisions(root: Path) -> None:
    """Reset damaged setup decisions, recorded in the vault history; answers stay."""
    previous = fileio.read_text(root, choices.DECISIONS)
    apply_changes(
        root,
        op="onboarding_repair",
        by="owner",
        files=[FileChange(choices.DECISIONS, previous, "{}\n")],
        consent=None,
    )


def reinitialize(root: Path, owner: str, password: str) -> None:
    """After a full reset: set a new master password and record the owner's name again."""
    secret_store.initialize(root, password)
    previous = fileio.read_text(root, OWNER_FILE)
    content = json.dumps({"name": owner}) + "\n"
    if previous is None:
        fileio.write_new(root, OWNER_FILE, content)
    else:
        fileio.replace(root, OWNER_FILE, content)
