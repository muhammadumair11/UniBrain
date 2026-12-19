"""Remove only identifiable UniBrain additions; preserve unrelated client settings."""

import json
import re
import tomllib
from pathlib import Path
from typing import Any

from brain.history.state import digest
from brain.kernel.blocks.paths import plain_files
from brain.kernel.notes.catalog import MANAGED_INSTRUCTIONS, MANAGED_MARKERS
from brain.onboarding.setup import client_commands, clients, guides, local
from brain.onboarding.setup.env import Env
from brain.skills import registry


def prepare(root: Path | None) -> dict[Path, bytes | None]:
    changes: dict[Path, bytes | None] = {}
    for client, path in clients.detected(Env.current()).items():
        if not path.is_file():
            continue
        if path.is_symlink():
            raise ValueError(f"Client configuration is linked: {path}")
        _client_entry(root, client, path, changes)
    source = local.installation_root()
    _guide_changes(source, changes)
    for path in client_commands.removals(source):
        changes[path] = None
    _skill_changes(source, root, changes)
    if root and root.is_dir():
        _remove_session_hooks(root, changes)
        _instruction_changes(root, changes)
    return changes


def _client_entry(
    root: Path | None, client: str, path: Path, changes: dict[Path, bytes | None]
) -> None:
    """Remove this engine's entries from one client configuration, refusing edited ones."""
    raw = path.read_text(encoding="utf-8")
    expected = clients.command(root or local.installation_root(), client)
    if client == "opencode":
        expected = {
            "type": "local",
            "command": [expected["command"], *expected["args"]],
            "enabled": True,
        }
    # This engine's original client keys were based on the vault path.
    keys = (
        tuple(prefix + digest(str(root))[:8] for prefix in ("unibrain_", "brain_")) if root else ()
    )
    if client == "codex":
        raw = _codex_cleanup(path, raw, keys, expected)
        if raw != path.read_text(encoding="utf-8"):
            changes[path] = raw.encode()
        return
    document = json.loads(raw)
    group = document.get("mcp" if client == "opencode" else "mcpServers", {})
    changed = False
    for key in keys:
        if key not in group:
            continue
        if group[key] != expected:
            raise ValueError(f"UniBrain client entry was edited; review it manually: {path}")
        del group[key]
        changed = True
    if changed:
        changes[path] = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode()


def _codex_cleanup(path: Path, raw: str, keys: tuple[str, ...], expected: dict[str, Any]) -> str:
    document = tomllib.loads(raw)
    for key in keys:
        entry = document.get("mcp_servers", {}).get(key)
        if entry is None:
            continue
        if entry != expected:
            raise ValueError(f"UniBrain client entry was edited; review it manually: {path}")
        pattern = rf"(?ms)^\[mcp_servers\.{re.escape(key)}\][^\S\n]*\n.*?(?=^\[|\Z)"
        raw, count = re.subn(pattern, "", raw)
        if count != 1:
            raise ValueError(f"Could not isolate the UniBrain TOML section: {path}")
    return raw


def _guide_changes(source: Path, changes: dict[Path, bytes | None]) -> None:
    for name in guides.GUIDES:
        path = source / name
        if path.is_file():
            # UniBrain's block runs from its marker to the end, whichever guide version it holds.
            kept = guides.owner_part(path.read_text(encoding="utf-8"))
            if kept is not None:
                changes[path] = (kept + "\n").encode() if kept else None


def _skill_changes(source: Path, root: Path | None, changes: dict[Path, bytes | None]) -> None:
    # Only generated skill copies, identified by their dedicated ownership marker.
    for base in (source, *((root,) if root and root.is_dir() else ())):
        for directory in registry.CLIENT_DIRS:
            folder = base / directory
            if not folder.is_dir():
                continue
            for skill in folder.iterdir():
                if skill.is_dir() and any(
                    (skill / marker).is_file() for marker in registry.MANAGED_MARKERS
                ):
                    for file in plain_files(skill):
                        changes[file] = None


def _instruction_changes(root: Path, changes: dict[Path, bytes | None]) -> None:
    for name in sorted(MANAGED_INSTRUCTIONS):
        path = root / name
        if path.is_file():
            lines = path.read_text(encoding="utf-8").splitlines()
            if lines and lines[0] in MANAGED_MARKERS:
                changes[path] = None


def _remove_session_hooks(root: Path, changes: dict[Path, bytes | None]) -> None:
    """Drop UniBrain's Claude Code session hooks from the vault; they name this checkout."""
    path = root / ".claude/settings.json"
    if not path.is_file() or path.is_symlink():
        return
    document = json.loads(path.read_text(encoding="utf-8"))
    hooks = document.get("hooks") if isinstance(document, dict) else None
    if not isinstance(hooks, dict):
        return
    kept = {
        event: [group for group in groups if "client_hook" not in json.dumps(group)]
        for event, groups in hooks.items()
        if isinstance(groups, list)
    }
    kept = {event: groups for event, groups in kept.items() if groups}
    if kept == hooks:
        return
    if kept:
        document["hooks"] = kept
    else:
        document.pop("hooks")
    changes[path] = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode()
