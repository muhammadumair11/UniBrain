"""The backups this installation has registered, and making a new one."""

import json
from pathlib import Path
from typing import Any

from brain.kernel.context import Consent
from brain.kernel.io import fileio
from brain.onboarding import vault
from brain.onboarding.management.core import _safe, require_owner
from brain.onboarding.setup import local


def backup_registry() -> Path:
    return local.config_path().with_suffix(".backups.json")


def backups() -> list[str]:
    path = backup_registry()
    return json.loads(path.read_text()) if path.exists() else []


def create_backup(
    root: Path, destination: Path, password: str, *, consent: Consent | None = None
) -> dict[str, Any]:
    require_owner(consent=consent)
    root = _safe(root)
    vault.backup(root, destination, password)
    path = backup_registry()
    values = list(dict.fromkeys([*backups(), str(destination.resolve())]))
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(values)
    if path.exists():
        fileio.replace(path.parent, path.name, text)
    else:
        fileio.write_new(path.parent, path.name, text)
    return {"backup": str(destination.resolve()), "verified": True}
