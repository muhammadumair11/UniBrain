"""Step 9: connect the AI client: start guides and skills in the checkout, ask-before-send rules.

Done when ``AGENTS.md`` (read by OpenCode) carries the start guide and the ask-before-send rules
are in place or the owner declined them. MCP connections are optional and checked by doctor.
"""

from collections.abc import Mapping
from typing import Any

from brain.kernel.blocks.steps import Assessment, State
from brain.onboarding import choices
from brain.onboarding.setup import connect
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.steps._common import vault

SETTLED = frozenset({"applied", "declined"})


class ClientConnect:
    id = "client-connect"
    title = "Connect the AI client"
    requires = ("vault-setup",)

    def probe(self, env: Env) -> dict[str, Any]:
        root = vault(env)
        facts: dict[str, Any] = {"guides": connect.guide_states(env.source)}
        if root is None:
            return facts | {"permissions": None, "missing_rules": None}
        try:
            missing = sorted(connect.planned_permissions(root, env.source))
        except ValueError as exc:  # a settings file only the owner can sort out
            missing = [f"review by hand: {exc}"]
        decided = choices.decisions(root).get(connect.DECISION)
        return facts | {"permissions": decided, "missing_rules": missing}

    def verify(self, facts: Mapping[str, Any]) -> bool:
        rules = facts["permissions"] in SETTLED or facts["missing_rules"] == []
        return facts["guides"]["AGENTS.md"] == "present" and rules

    def assess(self, facts: Mapping[str, Any], choices: Mapping[str, Any]) -> Assessment:
        return Assessment(
            State.NEEDS_CHOICE,
            "The AI client's start guide or ask-before-send rules are not in place.",
            "Explain to the owner: UniBrain adds its start guide to AGENTS.md, CLAUDE.md and "
            "GEMINI.md in the checkout and copies its skills and its start, status and end "
            "commands for OpenCode, Claude Code and Gemini CLI there. In the vault it can make "
            "Claude Code and OpenCode ask before messaging tools send, stop them (and Gemini CLI) "
            "editing vault "
            "files directly, and give Claude Code hooks that start and end a UniBrain session "
            "for each conversation. Ask whether they want these vault rules, then run "
            "`unibrain setup_plan client-connect` (add --skip-permissions if they decline that "
            "part).",
        )
