"""Plan and apply the client-connect step: what the AI client reads, and what it must ask first.

Three parts, previewed together and approved in chat:

* the start guide added to ``AGENTS.md``, ``CLAUDE.md`` and ``GEMINI.md`` in the source checkout
  (text the owner wrote above the marker is kept);
* UniBrain's skills copied to ``.agents/skills`` and ``.claude/skills`` there;
* optionally, rules that make Claude Code and OpenCode, opened in the vault, ask before
  messaging tools send. The owner may decline this part; the decision is recorded.

MCP connections are separate (``clients propose``) and not needed to finish setup.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brain.kernel.blocks.digest import sha256_json, sha256_text
from brain.onboarding import choices
from brain.onboarding.setup import client_commands, clients, guides
from brain.onboarding.setup.env import Env

DECISION = "client-permissions"
PERMISSION_FILES = (".claude/settings.json", "opencode.json", ".gemini/settings.json")


def _text(path: Path) -> str | None:
    return path.read_text(encoding="utf-8") if path.is_file() else None


def planned_permissions(root: Path, checkout: Path | None = None) -> dict[str, str]:
    """The vault rules each settings file still needs (ask-before-send, edit guard and, given
    the checkout, Claude Code's session hooks); writes nothing."""
    asked: dict[str, str] = {}

    def record(path: Path, patch: str) -> bool:
        asked[path.relative_to(root).as_posix()] = patch
        return False

    clients.update_permissions(root, ask=record, checkout=checkout)
    return asked


def guide_states(source: Path) -> dict[str, str]:
    """Per guide file: add, add below (owner text kept), update (older guide) or present."""
    wanted = guides.block(source) or ""
    return {name: guides.state(_text(source / name), wanted) for name in guides.GUIDES}


@dataclass(frozen=True)
class ConnectPlan:
    source: Path
    root: Path
    guides: dict[str, str]
    permissions: dict[str, str] | None
    """Planned additions per file, or None when the owner declined this part."""
    before: dict[str, str | None] = field(default_factory=dict)
    removed: dict[str, list[str]] = field(default_factory=dict)
    """Per guide being updated: lines of the old block it drops (a copy is kept)."""

    @property
    def state_digest(self) -> str:
        return sha256_json(
            {
                "source": str(self.source),
                "root": str(self.root),
                "guides": self.guides,
                "permissions": self.permissions,
                "before": self.before,
            },
            sort_keys=True,
        )

    def preview(self) -> dict[str, Any]:
        notices = [
            "Guide files are changed in the UniBrain source checkout, not in the vault. An "
            "older UniBrain block is replaced; a copy of each changed file is kept first.",
            "Connecting a client over MCP is separate (`clients propose`) and optional.",
        ]
        if self.permissions is None:
            notices.append("Ask-before-send rules: declined by the owner; nothing is added.")
        return {
            "step": "client-connect",
            "checkout": str(self.source),
            "vault": str(self.root),
            "guides": self.guides,
            "guide_lines_removed": self.removed,
            "skills": "Copied to .agents/skills and .claude/skills in the checkout.",
            "client_commands": command_states(self.source),
            "ask_before_send": self.permissions,
            "notices": notices,
        }


def command_states(source: Path) -> dict[str, str]:
    """Per client command file: add, update, present, or kept (the owner's own file)."""
    states = {}
    for relative, text in client_commands.files(source).items():
        current = _text(source / relative)
        states[relative] = (
            "add"
            if current is None
            else "kept"
            if not client_commands.managed(current)
            else "present"
            if current == text
            else "update"
        )
    return states


def plan(env: Env, *, permissions: bool) -> ConnectPlan:
    root = env.bound_vault()
    if root is None or not (root / "_brain/manifest.json").is_file():
        raise ValueError("Set up the vault first: plan it with `unibrain setup_plan vault-setup`.")
    files = [env.source / name for name in guides.GUIDES]
    files += [env.source / name for name in client_commands.files(env.source)]
    files += [root / name for name in PERMISSION_FILES]
    before = {
        str(path): (sha256_text(text) if (text := _text(path)) is not None else None)
        for path in files
    }
    wanted = guides.block(env.source) or ""
    removed = {
        name: lines
        for name in guides.GUIDES
        if (lines := guides.removed_lines(_text(env.source / name), wanted))
    }
    return ConnectPlan(
        env.source,
        root,
        guide_states(env.source),
        planned_permissions(root, env.source) if permissions else None,
        before,
        removed,
    )


def apply(env: Env, selected: ConnectPlan) -> dict[str, Any]:
    guides.provision(env)
    outcome: dict[str, Any]
    if selected.permissions is None:
        outcome = {"declined": True}
        choices.save_decision(selected.root, DECISION, "declined", consent=None)
    else:
        outcome = clients.update_permissions(
            selected.root, ask=lambda *_: True, checkout=selected.source
        )
        choices.save_decision(selected.root, DECISION, "applied", consent=None)
    return {
        "status": "completed",
        "applied": True,
        "guides": guide_states(selected.source),
        "ask_before_send": outcome,
        "next_action": "Run `unibrain setup_status` for the next step.",
    }
