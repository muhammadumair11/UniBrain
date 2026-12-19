"""Where Obsidian and vaults usually are on Linux, including Flatpak and Snap installs."""

from pathlib import Path

from brain.onboarding.setup.env import Env

FLATPAK = "md.obsidian.Obsidian"


def obsidian_apps(env: Env) -> list[Path]:
    return [
        env.system / "opt/Obsidian/obsidian",
        env.system / "opt/obsidian/obsidian",
        env.system / "snap/bin/obsidian",
        env.system / "var/lib/flatpak/exports/bin" / FLATPAK,
        env.home / ".local/share/flatpak/exports/bin" / FLATPAK,
    ]


def install_command(env: Env) -> str | None:
    """How to install Obsidian here with a package manager, if one is available."""
    if env.which("flatpak"):
        return f"flatpak install flathub {FLATPAK}"
    if env.which("snap"):
        return "sudo snap install obsidian --classic"
    return None


def obsidian_lists(env: Env) -> list[Path]:
    config = env.folder("XDG_CONFIG_HOME", env.home / ".config")
    return [
        config / "obsidian/obsidian.json",
        env.home / ".var/app" / FLATPAK / "config/obsidian/obsidian.json",
        env.home / "snap/obsidian/current/.config/obsidian/obsidian.json",
    ]


def documents(env: Env) -> Path:
    return env.home / "Documents"


def vault_roots(env: Env) -> list[tuple[Path, int]]:
    """Folders to scan for vaults, each with how many levels to look down."""
    return [
        (documents(env), 2),
        (env.home / "Dropbox", 2),
        (env.home / "Nextcloud", 2),
        (env.home, 1),
    ]
