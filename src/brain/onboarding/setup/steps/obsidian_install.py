"""Step 2: is Obsidian installed? If not, say how to install it; UniBrain never runs installers.

The AI asks the owner in chat. With their yes it runs the suggested command in its own shell,
where the client's own permission prompt applies; otherwise the owner downloads Obsidian.
"""

from collections.abc import Mapping
from typing import Any

from brain.kernel.blocks.steps import Assessment, State
from brain.onboarding.setup.discovery import find_obsidian
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.platforms import for_env

DOWNLOAD = "https://obsidian.md/download"


class ObsidianInstall:
    id = "obsidian-install"
    title = "Install Obsidian"
    requires = ("environment",)

    def probe(self, env: Env) -> dict[str, Any]:
        return find_obsidian(env) | {
            "install_command": for_env(env).install_command(env),
            "download": DOWNLOAD,
        }

    def verify(self, facts: Mapping[str, Any]) -> bool:
        return facts["path"] is not None

    def assess(self, facts: Mapping[str, Any], choices: Mapping[str, Any]) -> Assessment:
        command = facts.get("install_command")
        if not command:
            how = f"Ask the owner to download and install it from {DOWNLOAD}."
        elif command.startswith("sudo "):  # asks for the owner's system password
            how = (
                f"The owner runs `{command}` in their own terminal (it asks for their system "
                f"password, never in chat), or downloads it from {DOWNLOAD}."
            )
        else:
            how = (
                f"With the owner's yes in chat, run `{command}` in your own shell (UniBrain "
                f"does not run it); otherwise they download it from {DOWNLOAD}."
            )
        return Assessment(
            State.NEEDS_OWNER,
            "Obsidian is not installed, or not where UniBrain can find it.",
            f"Ask the owner whether to install Obsidian. {how} Then run `unibrain setup_status`. "
            "If it is installed somewhere unusual, the owner runs "
            "`uv run unibrain setup --obsidian PATH` in their own terminal.",
        )
