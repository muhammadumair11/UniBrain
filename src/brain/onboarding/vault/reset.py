"""Put a vault's template files back, after the owner reviewed the plan."""

import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from brain.kernel.blocks.paths import file_hashes
from brain.kernel.io import fileio
from brain.onboarding.vault.template import MANIFEST, _check, _hash, _template_files, _write_tree


def reset_plan(root: Path, template: Path) -> tuple[dict[str, bytes], dict[str, Any]]:
    raw = fileio.read_text(root, MANIFEST)
    if raw is None:
        raise ValueError("Reset requires a UniBrain vault with a template manifest.")
    original = json.loads(raw)
    files = _template_files(template)
    hashes = {name: _hash(payload) for name, payload in files.items()}
    if (
        not isinstance(original, dict)
        or original.get("version") != 1
        or not isinstance(original.get("files"), dict)
        or not original["files"]
        or any(
            not isinstance(name, str)
            or not isinstance(value, str)
            or re.fullmatch(r"[0-9a-f]{64}", value) is None
            for name, value in original["files"].items()
        )
    ):
        raise ValueError("Reset requires a valid UniBrain version-1 template manifest.")
    if root.is_symlink() or (hasattr(root, "is_junction") and root.is_junction()):
        raise ValueError("Reset requires the actual vault folder, not a linked path.")
    inventory = file_hashes(root)
    return files, {
        "vault": str(root.resolve()),
        "remove": sorted(inventory.keys() - files.keys() - {MANIFEST}),
        "restore": sorted(name for name, value in hashes.items() if inventory.get(name) != value),
        "inventory": inventory,
    }


def reset(root: Path, template: Path, expected: dict[str, str]) -> None:
    files, plan = reset_plan(root, template)
    if plan["inventory"] != expected:
        raise ValueError("The vault changed after preview. Review the new reset list.")
    work = Path(tempfile.mkdtemp(prefix=".brain-reset-", dir=root.parent))
    stage, previous = work / "fresh", work / "previous"
    try:
        _write_tree(stage, files)
        _check(stage)
        if reset_plan(root, template)[1]["inventory"] != expected:
            raise ValueError("The vault changed while staging reset.")
        root.rename(previous)
        try:
            stage.rename(root)
        except OSError:
            previous.rename(root)
            raise
        shutil.rmtree(previous)
    finally:
        if not previous.exists():
            shutil.rmtree(work)
