"""Where Obsidian and vaults usually are on macOS."""

from pathlib import Path

from brain.onboarding.setup.env import Env


def obsidian_apps(env: Env) -> list[Path]:
    return [
        env.system / "Applications/Obsidian.app/Contents/MacOS/Obsidian",
        env.home / "Applications/Obsidian.app/Contents/MacOS/Obsidian",
    ]


def install_command(env: Env) -> str | None:
    """How to install Obsidian here with a package manager, if one is available."""
    return "brew install --cask obsidian" if env.which("brew") else None


def obsidian_lists(env: Env) -> list[Path]:
    return [env.home / "Library/Application Support/obsidian/obsidian.json"]


def documents(env: Env) -> Path:
    return env.home / "Documents"


def vault_roots(env: Env) -> list[tuple[Path, int]]:
    """Folders to scan for vaults, each with how many levels to look down."""
    storage = env.home / "Library/CloudStorage"
    try:
        clouds = sorted(storage.iterdir()) if storage.is_dir() else []
    except OSError:  # macOS may refuse access until the owner allows it
        clouds = []
    return [
        (env.home / "Library/Mobile Documents/iCloud~md~obsidian/Documents", 1),
        (documents(env), 2),
        (env.home / "Desktop", 1),
        *((cloud, 2) for cloud in clouds if cloud.is_dir()),
        (env.home / "Dropbox", 2),
        (env.home, 1),
    ]
