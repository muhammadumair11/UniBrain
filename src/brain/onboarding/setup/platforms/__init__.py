"""Per-OS answers to "where are things": one small module each, the same functions in all."""

from pathlib import Path
from typing import Protocol

from brain.onboarding.setup.env import Env
from brain.onboarding.setup.platforms import linux, macos, windows


class Platform(Protocol):
    def obsidian_apps(self, env: Env) -> list[Path]: ...
    def install_command(self, env: Env) -> str | None: ...
    def obsidian_lists(self, env: Env) -> list[Path]: ...
    def documents(self, env: Env) -> Path: ...
    def vault_roots(self, env: Env) -> list[tuple[Path, int]]: ...


_BY_PLATFORM: dict[str, Platform] = {"darwin": macos, "win32": windows}


def for_env(env: Env) -> Platform:
    """The platform module for ``env``; other Unix systems use the Linux locations."""
    return _BY_PLATFORM.get(env.platform, linux)
