"""Owner-reviewed client connection plans; never retain unrelated client config in the vault."""

import json
from pathlib import Path
from typing import Any

from brain.history.changelog import FileChange
from brain.kernel.blocks.digest import sha256_json
from brain.kernel.io import fileio
from brain.onboarding.setup import clients
from brain.onboarding.setup.env import Env

CLIENTS = ("claude-desktop", "claude-code", "codex", "opencode")
PREFIX = "_brain/client-plans/"


def digest(raw: str | None) -> str:
    return sha256_json(raw)


def plan(root: Path, client: str) -> FileChange:
    found = clients.detected(Env.current())
    if client not in CLIENTS or client not in found:
        raise ValueError("Choose a detected local client: " + ", ".join(CLIENTS))
    target = found[client]
    prepared = clients.prepare(target, root, client)
    if prepared is None:
        raise ValueError("This client is already connected.")
    path = PREFIX + client + ".json"
    # Only the engine-generated addition and a freshness hash leave the client file.
    document = {
        "client": client,
        "target": str(target),
        "before_hash": digest(prepared["raw"]),
        "patch": prepared["patch"],
    }
    return FileChange(path, fileio.read_text(root, path), json.dumps(document, indent=2) + "\n")


def validate(root: Path, files: list[FileChange]) -> tuple[Path, dict[str, Any]]:
    if len(files) != 1 or files[0].after is None:
        raise ValueError("A client proposal must contain one connection plan.")
    document = json.loads(files[0].after)
    client = document.get("client")
    if client not in CLIENTS or files[0].path != PREFIX + client + ".json":
        raise ValueError("Unsupported client connection plan.")
    target = clients.detected(Env.current()).get(client)
    if target is None or str(target) != document.get("target"):
        raise ValueError("The detected client location changed; propose again.")
    prepared = clients.prepare(target, root, client)
    if (
        prepared is None
        or digest(prepared["raw"]) != document.get("before_hash")
        or prepared["patch"] != document.get("patch")
    ):
        raise ValueError("Client configuration changed after preview; propose again.")
    return target, prepared
