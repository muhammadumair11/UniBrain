"""Remove only identifiable UniBrain additions; preserve unrelated client settings."""

import json
import re
import tomllib
from pathlib import Path

from brain.core.catalog import MANAGED_INSTRUCTIONS, MANAGED_MARKERS
from brain.history.state import digest
from brain.onboarding import clients, installation, vault
from brain.skills import registry


def prepare(root: Path | None) -> dict[Path, bytes | None]:
    changes: dict[Path, bytes | None] = {}
    for client, path in clients.detected().items():
        if not path.is_file():
            continue
        if path.is_symlink():
            raise ValueError(f"Client configuration is linked: {path}")
        raw = path.read_text(encoding="utf-8")
        expected = clients.command(root or installation.installation_root(), client)
        if client == "opencode":
            expected = {
                "type": "local",
                "command": [expected["command"], *expected["args"]],
                "enabled": True,
            }
        # This engine's original client keys were based on the vault path.
        keys = (
            tuple(prefix + digest(str(root))[:8] for prefix in ("unibrain_", "brain_"))
            if root
            else ()
        )
        if client == "codex":
            document = tomllib.loads(raw)
            for key in keys:
                entry = document.get("mcp_servers", {}).get(key)
                if entry is None:
                    continue
                if entry != expected:
                    raise ValueError(
                        f"UniBrain client entry was edited; review it manually: {path}"
                    )
                pattern = rf"(?ms)^\[mcp_servers\.{re.escape(key)}\][^\S\n]*\n.*?(?=^\[|\Z)"
                raw, count = re.subn(pattern, "", raw)
                if count != 1:
                    raise ValueError(f"Could not isolate the UniBrain TOML section: {path}")
            if raw != path.read_text(encoding="utf-8"):
                changes[path] = raw.encode()
        else:
            document = json.loads(raw)
            group = document.get("mcp" if client == "opencode" else "mcpServers", {})
            changed = False
            for key in keys:
                if key not in group:
                    continue
                if group[key] != expected:
                    raise ValueError(
                        f"UniBrain client entry was edited; review it manually: {path}"
                    )
                del group[key]
                changed = True
            if changed:
                changes[path] = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode()
    source = installation.installation_root()
    marker = "<!-- UniBrain initialization -->"
    start = source / "docs/ai/START.md"
    generated = marker + "\n" + start.read_text(encoding="utf-8") if start.is_file() else None
    for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md"):
        path = source / name
        if path.is_file() and generated:
            raw = path.read_text(encoding="utf-8")
            if raw.endswith(generated):
                kept = raw[: -len(generated)].rstrip()
                changes[path] = (kept + "\n").encode() if kept else None
    # Only generated skill copies, identified by their dedicated ownership marker.
    for base in (source, *((root,) if root and root.is_dir() else ())):
        for directory in registry.CLIENT_DIRS:
            folder = base / directory
            if folder.is_dir():
                for skill in folder.iterdir():
                    if skill.is_dir() and any(
                        (skill / marker).is_file() for marker in registry.MANAGED_MARKERS
                    ):
                        for file in vault._plain_files(skill):
                            changes[file] = None
    if root and root.is_dir():
        for name in MANAGED_INSTRUCTIONS:
            path = root / name
            if path.is_file():
                lines = path.read_text(encoding="utf-8").splitlines()
                if lines and lines[0] in MANAGED_MARKERS:
                    changes[path] = None
    return changes
