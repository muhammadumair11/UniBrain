"""The engine's memory of each note's last known version.

To notice what the owner changed in Obsidian, and to make those changes undoable too, the
engine keeps the last version of every note it has seen:

* ``_brain/state/known.json`` maps each vault path to the SHA-256 of its last known text;
* ``_brain/state/blobs/ab/<sha256>`` holds each known text once (content-addressed, so a note
  that hasn't changed costs nothing extra).

Every change the engine applies updates this state. Observation (``history.observe``) compares
the vault with it. The state is derived data: deleting it only means the next observation
starts a fresh baseline.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
from collections.abc import Iterable, Mapping
from pathlib import Path

from brain.kernel.blocks.digest import sha256_text
from brain.kernel.io import fileio
from brain.kernel.notes.catalog import MANAGED_INSTRUCTIONS, MANAGED_MARKER

STATE_FOLDER = "_brain/state"
KNOWN_FILE = f"{STATE_FOLDER}/known.json"
BASELINE_FILE = f"{STATE_FOLDER}/baseline.json"
BLOB_FOLDER = f"{STATE_FOLDER}/blobs"


def digest(text: str) -> str:
    return sha256_text(text)


def load_known(root: Path) -> dict[str, str] | None:
    """Path to hash for every known note, or None if there is no baseline yet."""
    text = fileio.read_text(root, KNOWN_FILE)
    if text is None:
        return None
    data = json.loads(text)
    return {str(k): str(v) for k, v in data.items()}


def save_known(root: Path, known: Mapping[str, str]) -> None:
    text = json.dumps(dict(sorted(known.items())), indent=0, ensure_ascii=False) + "\n"
    path = fileio.vault_path(root, KNOWN_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        fileio.replace(root, KNOWN_FILE, text)
    else:
        fileio.write_new(root, KNOWN_FILE, text)


def load_baseline(root: Path) -> tuple[dt.date | None, dict[str, str]]:
    text = fileio.read_text(root, BASELINE_FILE)
    if text is None:
        return None, {}
    data = json.loads(text)
    return dt.date.fromisoformat(data["on"]), dict(data["versions"])


def save_baseline(root: Path, versions: Mapping[str, str], on: dt.date) -> None:
    """Keep the first dated observation so later observations cannot rewrite it."""
    if fileio.vault_path(root, BASELINE_FILE).exists():
        return
    text = json.dumps({"on": on.isoformat(), "versions": dict(versions)}, sort_keys=True)
    fileio.write_new(root, BASELINE_FILE, text + "\n")


def _blob_path(sha: str) -> str:
    return f"{BLOB_FOLDER}/{sha[:2]}/{sha}"


def store_blob(root: Path, text: str) -> str:
    sha = digest(text)
    relative = _blob_path(sha)
    if not fileio.vault_path(root, relative).exists():
        # Written by someone else meanwhile: the same content, by definition.
        with contextlib.suppress(FileExistsError):
            fileio.write_new(root, relative, text)
    return sha


def read_blob(root: Path, sha: str) -> str | None:
    return fileio.read_text(root, _blob_path(sha))


def remember(root: Path, versions: Iterable[tuple[str, str | None]]) -> None:
    """Record new versions after a change: (path, text) pairs; None means the file is gone.

    Does nothing until a baseline exists, so a vault that never ran observation pays no cost.
    """
    known = load_known(root)
    if known is None:
        return
    for path, text in versions:
        if text is None or (
            path in MANAGED_INSTRUCTIONS and text.startswith(MANAGED_MARKER + "\n")
        ):
            known.pop(path, None)
        else:
            known[path] = store_blob(root, text)
    save_known(root, known)
