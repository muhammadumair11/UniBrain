"""Uni-Brain: a second brain engine for Obsidian vaults.

Every AI reads and writes a vault through this engine, using the same templates
and rules, so the vault behaves the same whichever AI is connected. See README.md and the Atlas.
"""

import os

__version__ = "0.1.0"


def env_value(setting: str, default: str = "") -> str:
    """Read a Uni-Brain setting, accepting the original Brain spelling."""
    return os.environ.get(f"UNIBRAIN_{setting}", os.environ.get(f"BRAIN_{setting}", default))


def main() -> int:
    """Entry point for the Uni-Brain command."""
    from brain.interfaces.cli import main as run

    return run()
