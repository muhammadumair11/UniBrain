"""Read UniBrain settings from the environment."""

import os


def env_value(setting: str, default: str = "") -> str:
    """Read a UniBrain setting, accepting the original Brain spelling."""
    return os.environ.get(f"UNIBRAIN_{setting}", os.environ.get(f"BRAIN_{setting}", default))
