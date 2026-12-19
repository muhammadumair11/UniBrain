"""Where tasks live, their method fingerprint, and loading or saving one task."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from brain.history import changelog
from brain.history.changelog import FileChange
from brain.kernel.blocks.digest import sha256_json
from brain.kernel.blocks.json_store import JsonFolder
from brain.kernel.context import Consent
from brain.kernel.io import fileio
from brain.kernel.policy import OWNER

FOLDER = "_brain/operations"


COMMANDS = frozenset({"write", "capture", "append", "update_field", "update_section", "link"})


def fingerprint(value: Any) -> str:
    return sha256_json(value, sort_keys=True, ensure_ascii=False)


def _check(identifier: str) -> None:
    if not identifier.startswith("o_") or len(identifier) != 34:
        raise ValueError("Invalid operation ID.")
    if any(c not in "0123456789abcdef" for c in identifier[2:]):
        raise ValueError("Invalid operation ID.")


RECORDS = JsonFolder(FOLDER, "o_", _check)


def _path(identifier: str) -> str:
    return RECORDS.path(identifier)


def load(root: Path, identifier: str, actor: str) -> dict[str, Any]:
    value: dict[str, Any] | None = RECORDS.read(root, identifier)
    if value is None or (actor != OWNER and value["actor"] != actor):
        raise KeyError(identifier)
    return value


def _save(root: Path, value: dict[str, Any], actor: str, consent: Consent | None) -> None:
    path = _path(value["id"])
    before = fileio.read_text(root, path)
    after = RECORDS.dumps(value)
    if after != before:
        changelog.apply_changes(
            root,
            op="operation_state",
            by=actor,
            files=[FileChange(path, before, after)],
            consent=consent,
        )


def list_operations(root: Path, actor: str) -> list[dict[str, Any]]:
    found = (RECORDS.read(root, stem) for stem in RECORDS.identifiers(root))
    return [value for value in found if value and (actor == OWNER or value["actor"] == actor)]
