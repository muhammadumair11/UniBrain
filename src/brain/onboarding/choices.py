"""The owner's recorded answers to onboarding items: confirmed, declined or not applicable."""

import json
from pathlib import Path
from typing import Any

from brain.history import changelog
from brain.kernel.context import Consent
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.onboarding.recipe import item_id as item_id

DECISIONS = "_brain/onboarding/decisions.json"


def decisions(root: Path) -> dict[str, Any]:
    raw = fileio.read_text(root, DECISIONS)
    data = json.loads(raw) if raw else {}
    if not isinstance(data, dict):
        raise ValueError("Invalid onboarding decisions; repair them locally.")
    return data


def save_decision(
    root: Path, key: str, value: str, *, by: str = "owner", consent: Consent | None = None
) -> str:
    with vault_lock(root, by=by):
        previous = fileio.read_text(root, DECISIONS)
        data = decisions(root)
        data[key] = value
        change = changelog.apply_changes(
            root,
            op="onboarding_decision",
            by=by,
            files=[changelog.FileChange(DECISIONS, previous, json.dumps(data) + "\n")],
            consent=consent,
        )
    return change.id
