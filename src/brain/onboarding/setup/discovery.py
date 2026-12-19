"""Find Obsidian and the owner's existing vaults. Read-only, bounded, and never follows links."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from brain.onboarding.setup.env import Env
from brain.onboarding.setup.platforms import for_env

MANIFEST = "_brain/manifest.json"
MAX_VAULTS = 25
MAX_FOLDERS = 2000  # folders looked at per scan, so a huge home folder stays quick
MAX_NOTES = 5000
MAX_NOTE_FOLDERS = 2000  # folders walked while counting one vault's notes
SYNC = (
    ("mobile documents", "iCloud"),
    ("icloud", "iCloud"),
    ("dropbox", "Dropbox"),
    ("onedrive", "OneDrive"),
    ("googledrive", "Google Drive"),
    ("google drive", "Google Drive"),
    ("nextcloud", "Nextcloud"),
)


def is_obsidian_app(path: Path) -> bool:
    name = path.name.lower()
    return name in {"obsidian", "obsidian.exe", "md.obsidian.obsidian"} or (
        name.startswith("obsidian") and name.endswith(".appimage")
    )


def _installed(env: Env) -> list[tuple[Path, str]]:
    """Where an installed app may be, in order: command path, install folders, saved setting."""
    for command in ("Obsidian.exe", "obsidian"):
        if path := env.which(command):
            return [(Path(path), "command path")]
    apps = [(p, "install folder") for p in for_env(env).obsidian_apps(env)]
    custom = env.read_settings().get("obsidian")
    if isinstance(custom, str) and is_obsidian_app(Path(custom)):
        apps.append((Path(custom), "saved setting"))
    return apps


def obsidian_app(env: Env) -> str | None:
    """The installed Obsidian app, using process discovery only for unregistered installs."""
    for path, how in _installed(env):
        if how == "command path" or path.is_file():
            return str(path)
    running = find_obsidian(env)["path"]
    return str(running) if running else None


def find_obsidian(env: Env) -> dict[str, Any]:
    """The installed Obsidian app, how it was found, and whether it is running."""
    running = [p for p in env.processes() if is_obsidian_app(Path(p))]
    apps = _installed(env) + [(Path(p), "running app") for p in running]
    found = next(((str(p), how) for p, how in apps if how == "command path" or p.is_file()), None)
    return {
        "path": found[0] if found else None,
        "found_by": found[1] if found else None,
        "running": bool(running),
    }


def remember_obsidian(env: Env, path: Path) -> None:
    """Save the Obsidian app the owner pointed to (a portable install, say)."""
    path = path.expanduser().resolve()
    if not path.is_file() or not is_obsidian_app(path):
        raise ValueError("Select the installed Obsidian executable, not a vault folder.")
    env.write_settings({"obsidian": str(path)})


def discover_obsidian(env: Env) -> str | None:
    """Setup's broader search: on Windows also ask Windows itself, then remember what it finds."""
    if found := obsidian_app(env):
        return found
    if env.platform != "win32":
        return None
    from brain.onboarding.setup.platforms import windows

    for value in windows.registered_obsidian():
        path = Path(os.path.expandvars(value.strip().strip('"')))
        if path.is_absolute() and path.is_file() and is_obsidian_app(path):
            remember_obsidian(env, path)
            return str(path.resolve())
    return None


def listed_vaults(env: Env) -> dict[Path, bool]:
    """Vaults in Obsidian's own vault list, each with whether Obsidian has it open."""
    found: dict[Path, bool] = {}
    for listing in for_env(env).obsidian_lists(env):
        try:
            data = json.loads(listing.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        entries = data.get("vaults") if isinstance(data, dict) else None
        for entry in entries.values() if isinstance(entries, dict) else ():
            path = entry.get("path") if isinstance(entry, dict) else None
            if isinstance(path, str) and Path(path).is_absolute():
                key = Path(path).resolve()
                found[key] = found.get(key, False) or bool(entry.get("open"))
    return found


def scanned_vaults(env: Env) -> list[Path]:
    """Folders holding ``.obsidian`` in the usual places, looking only a few levels down."""
    found: list[Path] = []
    budget = MAX_FOLDERS
    for root, depth in for_env(env).vault_roots(env):
        level = [root]
        for _ in range(depth + 1):
            following: list[Path] = []
            for folder in level:
                if budget <= 0:
                    return found
                budget -= 1
                if (folder / ".obsidian").is_dir():
                    if folder not in found:
                        found.append(folder)
                    continue  # a vault's subfolders are its notes, not more vaults
                following.extend(_subfolders(folder))
            level = following
    return found


def _subfolders(folder: Path) -> list[Path]:
    try:
        with os.scandir(folder) as entries:
            return sorted(
                Path(e.path)
                for e in entries
                if e.is_dir(follow_symlinks=False) and not e.name.startswith((".", "$"))
            )
    except OSError:
        return []


def _notes(folder: Path) -> tuple[int, bool]:
    """Notes in a vault, and whether counting stopped early (too many notes or folders)."""
    count = 0
    for walked, (_dirpath, dirnames, filenames) in enumerate(os.walk(folder)):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        count += sum(1 for name in filenames if name.endswith(".md"))
        if count >= MAX_NOTES or walked >= MAX_NOTE_FOLDERS:
            return min(count, MAX_NOTES), True
    return count, False


def sync_service(path: Path) -> str | None:
    """The sync service a folder sits in, judged by its path."""
    text = path.as_posix().lower()
    return next((service for marker, service in SYNC if marker in text), None)


def describe(
    path: Path, env: Env, *, listed: bool, open_: bool, bound: Path | None
) -> dict[str, Any]:
    exists = (path / ".obsidian").is_dir()
    notes, capped = _notes(path) if exists else (0, False)
    return {
        "path": str(path),
        "exists": exists,
        "in_obsidian_list": listed,
        "open_in_obsidian": open_,
        "notes": notes,
        "notes_capped": capped,
        "unibrain": (path / MANIFEST).is_file(),
        "bound": bound is not None and path.resolve() == bound,
        "sync": sync_service(path),
        "inside_source": path.resolve().is_relative_to(env.source.resolve()),
    }


def vaults(env: Env, bound: Path | None) -> list[dict[str, Any]]:
    """Every vault found, the bound one first, then those Obsidian lists, then scanned ones."""
    listed = listed_vaults(env)
    order: list[Path] = [*([bound] if bound else []), *listed, *scanned_vaults(env)]
    seen: set[Path] = set()
    rows: list[dict[str, Any]] = []
    for path in order:
        key = path.resolve()
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            describe(path, env, listed=key in listed, open_=listed.get(key, False), bound=bound)
        )
        if len(rows) >= MAX_VAULTS:
            break
    return rows
