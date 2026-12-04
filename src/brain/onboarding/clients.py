"""Preview and apply local MCP configuration."""

import difflib
import json
import os
import shutil
import sys
import tomllib
from collections.abc import Callable
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any
from uuid import uuid4

from brain.core import fileio
from brain.history.state import digest


def detected() -> dict[str, Path]:
    home = Path.home()
    desktop = (
        Path(os.environ.get("APPDATA", home / "AppData/Roaming")) / "Claude"
        if sys.platform == "win32"
        else home / "Library/Application Support/Claude"
    )
    codex = Path(os.environ.get("CODEX_HOME", home / ".codex"))
    result = {}
    if desktop.is_dir():
        result["claude-desktop"] = desktop / "claude_desktop_config.json"
    if (home / ".claude.json").is_file() or shutil.which("claude"):
        result["claude-code"] = home / ".claude.json"
    if (codex / "config.toml").is_file() or shutil.which("codex"):
        result["codex"] = codex / "config.toml"
    opencode = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config")) / "opencode"
    if opencode.is_dir() or shutil.which("opencode"):
        result["opencode"] = opencode / "opencode.json"
    return result


def command(root: Path, client: str) -> dict[str, Any]:
    return {
        "command": sys.executable,
        "args": ["-m", "brain", "--client", client, "mcp"],
    }


def prepare(path: Path, root: Path, client: str) -> dict[str, Any] | None:
    raw = fileio.read_text(path.parent, path.name)
    entry = command(root, client)
    suffix = digest(str(root))[:8]
    key, legacy = f"unibrain_{suffix}", f"brain_{suffix}"
    if client == "codex":
        parsed = tomllib.loads(raw or "")
        servers = parsed.get("mcp_servers", {})
        existing = servers.get(key, servers.get(legacy))
        if existing == entry:
            return None
        if existing is not None:
            raise ValueError("The existing Uni-Brain entry needs to be updated manually.")
        addition = (
            f"\n[mcp_servers.{key}]\ncommand = {json.dumps(entry['command'], ensure_ascii=False)}\n"
        )
        addition += f"args = {json.dumps(entry['args'], ensure_ascii=False)}\n"
        updated = (raw or "").rstrip("\r\n") + "\n" + addition
        tomllib.loads(updated)
    elif client == "opencode":
        # OpenCode keeps local MCP servers under `mcp` with the command as one list.
        document = json.loads(raw or "{}")
        servers = document.setdefault("mcp", {})
        local = {"type": "local", "command": [entry["command"], *entry["args"]], "enabled": True}
        if servers.get(key, servers.get(legacy)) == local:
            return None
        if key in servers or legacy in servers:
            raise ValueError("The existing Uni-Brain entry needs to be updated manually.")
        servers[key] = local
        entry = local
        updated = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    else:
        document = json.loads(raw or "{}")
        servers = document.setdefault("mcpServers", {})
        if servers.get(key, servers.get(legacy)) == entry:
            return None
        if key in servers or legacy in servers:
            raise ValueError("The existing Uni-Brain entry needs to be updated manually.")
        servers[key] = entry
        updated = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    # Only show the exact entry to avoid printing unrelated user configuration or credentials.
    patch = (
        addition
        if client == "codex"
        else "".join(
            difflib.unified_diff(
                [],
                json.dumps(
                    {"mcp" if client == "opencode" else "mcpServers": {key: entry}}, indent=2
                ).splitlines(keepends=True),
                tofile=path.name,
            )
        )
    )
    return {"raw": raw, "updated": updated, "patch": patch}


def update(path: Path, root: Path, client: str, *, ask: Callable[[Path, str], bool]) -> str:
    planned = prepare(path, root, client)
    if planned is None:
        return "configured"
    if not ask(path, planned["patch"]):
        return "skipped"
    _save(path.parent, path.name, planned["raw"], planned["updated"])
    return "updated"


# ------------------------------------------------------------------ asking before sending
OUTBOUND = "_brain/outbound.yaml"
DEFAULT_SERVERS = (
    "gmail", "google_workspace", "outlook", "slack", "whatsapp", "telegram", "discord",
    "linkedin", "twitter", "composio",
)  # fmt: skip
VERBS = ("send", "reply", "forward", "post", "publish", "comment", "invite", "message", "share")


def _servers(root: Path) -> list[str]:
    from ruamel.yaml import YAML

    raw = fileio.read_text(root, OUTBOUND)
    data = YAML(typ="safe").load(raw) if raw else None
    listed = data.get("servers") if isinstance(data, dict) else None
    names = listed if isinstance(listed, list) else list(DEFAULT_SERVERS)
    return [str(name) for name in names if str(name).replace("_", "").replace("-", "").isalnum()]


def ask_rules(root: Path) -> dict[str, list[str]]:
    """Tool patterns each client must confirm with the owner before running."""
    servers = _servers(root)
    return {
        "claude": [f"mcp__{server}__*{verb}*" for server in servers for verb in VERBS],
        "opencode": [f"{server}_*{verb}*" for server in servers for verb in VERBS],
    }


def _save(root: Path, relative: str, raw: str | None, updated: str) -> None:
    if fileio.read_text(root, relative) != raw:
        raise ValueError("The configuration changed after preview. Run setup again.")
    if raw is None:
        fileio.write_new(root, relative, updated)
    else:
        fileio.write_new(root, f"{relative}.brain-backup-{uuid4().hex}", raw)
        fileio.replace(root, relative, updated)


def update_permissions(root: Path, *, ask: Callable[[Path, str], bool]) -> dict[str, str]:
    """Make Claude Code and OpenCode, opened in the vault, ask before messaging tools send.

    Writes the vault's project settings (`.claude/settings.json`, `opencode.json`) after the
    owner approves the exact additions, with a backup of any previous file. Codex asks before
    tool calls according to its own approval policy, which Uni-Brain leaves to the owner.
    """
    rules = ask_rules(root)
    result: dict[str, str] = {}
    claude_path = ".claude/settings.json"
    raw = fileio.read_text(root, claude_path)
    document = json.loads(raw or "{}")
    permissions = document.setdefault("permissions", {})
    current = permissions.setdefault("ask", [])
    missing = [rule for rule in rules["claude"] if rule not in current]
    if not missing:
        result["claude"] = "configured"
    elif ask(root / claude_path, json.dumps({"permissions": {"ask": missing}}, indent=2)):
        current.extend(missing)
        _save(root, claude_path, raw, json.dumps(document, ensure_ascii=False, indent=2) + "\n")
        result["claude"] = "updated"
    else:
        result["claude"] = "skipped"
    opencode_path = "opencode.json"
    raw = fileio.read_text(root, opencode_path)
    document = json.loads(raw or "{}")
    if "permissions" in document:
        result["opencode"] = "manual-review"
        return result
    permission = document.setdefault("permission", {})
    if not isinstance(permission, dict):
        raise ValueError("opencode.json sets one permission for every tool; edit it by hand.")
    # Preserve explicit denials and correct exact allowances only after owner review.
    positions = {pattern: index for index, pattern in enumerate(permission)}
    denied = [pattern for pattern, value in permission.items() if value == "deny"]
    allowed = [pattern for pattern, value in permission.items() if value == "allow"]
    conflicts = {
        rule
        for rule in rules["opencode"]
        if any(fnmatchcase(rule, pattern) or fnmatchcase(pattern, rule) for pattern in denied)
    }
    additions = {
        rule: "ask"
        for rule in rules["opencode"]
        if rule not in conflicts
        and (
            permission.get(rule) != "ask"
            or any(
                positions[pattern] > positions[rule]
                and (fnmatchcase(rule, pattern) or fnmatchcase(pattern, rule))
                for pattern in allowed
            )
        )
    }
    if not additions:
        result["opencode"] = "configured"
    elif ask(root / opencode_path, json.dumps({"permission": additions}, indent=2)):
        # Move updated rules to the end, matching OpenCode's ordered permissions.
        for rule, effect in additions.items():
            permission.pop(rule, None)
            permission[rule] = effect
        _save(root, opencode_path, raw, json.dumps(document, ensure_ascii=False, indent=2) + "\n")
        result["opencode"] = "updated"
    else:
        result["opencode"] = "skipped"
    if conflicts:
        result["opencode"] += " (overlapping deny rules need review)"
    return result
