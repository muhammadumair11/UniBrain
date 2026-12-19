"""Preview and apply local MCP configuration for the AI clients found on this machine.

Client locations come from ``Env`` only, so checks never read or change real client settings.
"""

import difflib
import json
import sys
import tomllib
from collections.abc import Callable
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any
from uuid import uuid4

from brain.history.state import digest
from brain.kernel.blocks.yaml_text import load_yaml
from brain.kernel.io import fileio
from brain.onboarding.setup import local
from brain.onboarding.setup.env import Env


def detected(env: Env) -> dict[str, Path]:
    home = env.home
    desktop = (
        env.folder("APPDATA", home / "AppData/Roaming") / "Claude"
        if env.platform == "win32"
        else home / "Library/Application Support/Claude"
    )
    codex = env.folder("CODEX_HOME", home / ".codex")
    result = {}
    if desktop.is_dir():
        result["claude-desktop"] = desktop / "claude_desktop_config.json"
    if (home / ".claude.json").is_file() or env.which("claude"):
        result["claude-code"] = home / ".claude.json"
    if (codex / "config.toml").is_file() or env.which("codex"):
        result["codex"] = codex / "config.toml"
    opencode = env.folder("XDG_CONFIG_HOME", home / ".config") / "opencode"
    if opencode.is_dir() or env.which("opencode"):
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
            raise ValueError("The existing UniBrain entry needs to be updated manually.")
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
            raise ValueError("The existing UniBrain entry needs to be updated manually.")
        servers[key] = local
        entry = local
        updated = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    else:
        document = json.loads(raw or "{}")
        servers = document.setdefault("mcpServers", {})
        if servers.get(key, servers.get(legacy)) == entry:
            return None
        if key in servers or legacy in servers:
            raise ValueError("The existing UniBrain entry needs to be updated manually.")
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
    save(path.parent, path.name, planned["raw"], planned["updated"])
    return "updated"


# ------------------------------------------------------------------ asking before sending
OUTBOUND = "_brain/outbound.yaml"
DEFAULT_SERVERS = (
    "gmail", "google_workspace", "outlook", "slack", "whatsapp", "telegram", "discord",
    "linkedin", "twitter", "composio",
)  # fmt: skip
VERBS = ("send", "reply", "forward", "post", "publish", "comment", "invite", "message", "share")


def _servers(root: Path) -> list[str]:

    raw = fileio.read_text(root, OUTBOUND)
    data = load_yaml(raw) if raw else None
    listed = data.get("servers") if isinstance(data, dict) else None
    names = listed if isinstance(listed, list) else list(DEFAULT_SERVERS)
    return [str(name) for name in names if str(name).replace("_", "").replace("-", "").isalnum()]


EDIT = "edit"  # OpenCode's permission action for its write, edit and patch tools
CLAUDE_EDIT = ("Edit", "Write", "NotebookEdit")  # Claude Code's file-editing tools


def ask_rules(root: Path) -> dict[str, list[str]]:
    """Tool patterns each client must confirm with the owner before running."""
    servers = _servers(root)
    return {
        "claude": [f"mcp__{server}__*{verb}*" for server in servers for verb in VERBS],
        "opencode": [f"{server}_*{verb}*" for server in servers for verb in VERBS],
    }


def save(root: Path, relative: str, raw: str | None, updated: str) -> None:
    if fileio.read_text(root, relative) != raw:
        raise ValueError("The configuration changed after preview. Run setup again.")
    if raw is None:
        fileio.write_new(root, relative, updated)
    else:
        fileio.write_new(root, f"{relative}.brain-backup-{uuid4().hex}", raw)
        fileio.replace(root, relative, updated)


def claude_hooks(checkout: Path) -> dict[str, list[dict[str, Any]]]:
    """Claude Code session hooks that start and end a UniBrain session for each conversation."""
    cli = f"{local.cli_command(checkout)} --client claude-code"
    return {
        event: [
            {"hooks": [{"type": "command", "command": f"{cli} client_hook {step}", "timeout": 60}]}
        ]
        for event, step in (("SessionStart", "session-start"), ("SessionEnd", "session-end"))
    }


def _missing_hooks(document: dict[str, Any], checkout: Path | None) -> dict[str, Any]:
    if checkout is None:
        return {}
    present = json.dumps(document.get("hooks", {}))
    return {k: v for k, v in claude_hooks(checkout).items() if "client_hook" not in present}


GEMINI_EDIT = ("write_file", "replace")  # Gemini CLI's file-writing tools
GEMINI_PATH = ".gemini/settings.json"


def _gemini(root: Path, ask: Callable[[Path, str], bool], result: dict[str, str]) -> None:
    """Hide Gemini CLI's file-writing tools when it is opened in the vault (best effort).

    ``tools.exclude`` removes tools from what the model is offered; Gemini also asks before every
    edit unless the owner turned on automatic edits. An owner's ``tools.core`` allowlist or own
    exclusions are left alone.
    """
    raw = fileio.read_text(root, GEMINI_PATH)
    document = json.loads(raw or "{}")
    tools = document.get("tools", {})
    if not isinstance(tools, dict) or "core" in tools:
        result["gemini"] = "manual-review"
        return
    excluded = tools.get("exclude", [])
    missing = [name for name in GEMINI_EDIT if name not in excluded]
    if not missing:
        result["gemini"] = "configured"
    elif ask(root / GEMINI_PATH, json.dumps({"tools": {"exclude": missing}}, indent=2)):
        document.setdefault("tools", {})["exclude"] = [*excluded, *missing]
        save(root, GEMINI_PATH, raw, json.dumps(document, ensure_ascii=False, indent=2) + "\n")
        result["gemini"] = "updated"
    else:
        result["gemini"] = "skipped"


def update_permissions(
    root: Path, *, ask: Callable[[Path, str], bool], checkout: Path | None = None
) -> dict[str, str]:
    """Make Claude Code and OpenCode, opened in the vault, ask before messaging tools send.

    Given the ``checkout``, Claude Code also gets session hooks that start and end a UniBrain
    session for each conversation (``unibrain client_hook``); Claude Code runs project hooks
    only after the owner trusts the folder.
    Both also stop editing files directly, so opened in the vault they must use the engine:
    OpenCode gets ``"edit": "deny"`` (its write, edit and patch tools share that permission) and
    Claude Code denies ``Edit``, ``Write`` and ``NotebookEdit``. A rule the owner already set for
    one of those is left alone. Writes the vault's project settings
    (`.claude/settings.json`, `opencode.json`) after the owner approves the exact additions, with
    a backup of any previous file. Codex asks before tool calls according to its own approval
    policy, which UniBrain leaves to the owner.
    """
    rules = ask_rules(root)
    result: dict[str, str] = {}
    _claude(root, ask, checkout, rules["claude"], result)
    _gemini(root, ask, result)
    _opencode(root, ask, rules["opencode"], result)
    return result


def _claude(
    root: Path,
    ask: Callable[[Path, str], bool],
    checkout: Path | None,
    rules: list[str],
    result: dict[str, str],
) -> None:
    claude_path = ".claude/settings.json"
    raw = fileio.read_text(root, claude_path)
    document = json.loads(raw or "{}")
    permissions = document.setdefault("permissions", {})
    current = permissions.setdefault("ask", [])
    missing = [rule for rule in rules if rule not in current]
    owned = {*current, *permissions.get("allow", []), *permissions.get("deny", [])}
    # The owner's own rule for an editing tool is left alone, as for OpenCode below.
    guard = [tool for tool in CLAUDE_EDIT if not any(r.split("(")[0] == tool for r in owned)]
    patch: dict[str, list[str]] = {"ask": missing} if missing else {}
    if guard:
        patch["deny"] = guard
    hooks = _missing_hooks(document, checkout)
    preview: dict[str, Any] = {"permissions": patch} if patch else {}
    if hooks:
        preview["hooks"] = hooks
    if not preview:
        result["claude"] = "configured"
    elif ask(root / claude_path, json.dumps(preview, indent=2)):
        current.extend(missing)
        if guard:
            permissions.setdefault("deny", []).extend(guard)
        for event, groups in hooks.items():
            document.setdefault("hooks", {}).setdefault(event, []).extend(groups)
        save(root, claude_path, raw, json.dumps(document, ensure_ascii=False, indent=2) + "\n")
        result["claude"] = "updated"
    else:
        result["claude"] = "skipped"


def _opencode_additions(
    permission: dict[str, Any], rules: list[str]
) -> tuple[dict[str, str], set[str]]:
    """The ask rules OpenCode still needs, and the rules an owner's deny pattern overlaps."""
    # Preserve explicit denials and correct exact allowances only after owner review.
    positions = {pattern: index for index, pattern in enumerate(permission)}
    denied = [pattern for pattern, value in permission.items() if value == "deny"]
    allowed = [pattern for pattern, value in permission.items() if value == "allow"]
    conflicts = {
        rule
        for rule in rules
        if any(fnmatchcase(rule, pattern) or fnmatchcase(pattern, rule) for pattern in denied)
    }
    additions = {
        rule: "ask"
        for rule in rules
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
    return additions, conflicts


def _opencode(
    root: Path, ask: Callable[[Path, str], bool], rules: list[str], result: dict[str, str]
) -> None:
    opencode_path = "opencode.json"
    raw = fileio.read_text(root, opencode_path)
    document = json.loads(raw or "{}")
    if "permissions" in document:
        result["opencode"] = "manual-review"
        return
    permission = document.setdefault("permission", {})
    if not isinstance(permission, dict):
        raise ValueError("opencode.json sets one permission for every tool; edit it by hand.")
    additions, conflicts = _opencode_additions(permission, rules)
    if EDIT not in permission:
        additions[EDIT] = "deny"
    if not additions:
        result["opencode"] = "configured"
    elif ask(root / opencode_path, json.dumps({"permission": additions}, indent=2)):
        # Move updated rules to the end, matching OpenCode's ordered permissions.
        for rule, effect in additions.items():
            permission.pop(rule, None)
            permission[rule] = effect
        save(root, opencode_path, raw, json.dumps(document, ensure_ascii=False, indent=2) + "\n")
        result["opencode"] = "updated"
    else:
        result["opencode"] = "skipped"
    if conflicts:
        result["opencode"] += " (overlapping deny rules need review)"
