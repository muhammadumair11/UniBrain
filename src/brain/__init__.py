"""UniBrain: a second brain engine for Obsidian vaults.

Every AI reads and writes a vault through this engine, using the same templates
and rules, so the vault behaves the same whichever AI is connected. See README.md and the Atlas.
"""

from brain.version import __version__ as __version__


def main() -> int:
    """Entry point for the UniBrain command."""
    from brain.entrypoints.cli.main import main as run

    return run()
