"""Local, per-installation vault binding. Never stored in the source checkout."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from brain.core import fileio


def installation_root() -> Path:
    return Path(__file__).resolve().parents[3]


def config_path() -> Path:
    base = (
        Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
        if sys.platform == "win32"
        else Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    )
    key = hashlib.sha256(str(installation_root()).encode()).hexdigest()[:20]
    return base / "UniBrain" / "installations" / f"{key}.json"


def load() -> dict[str, Any]:
    path = config_path()
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("Invalid installation settings. Repair them with unibrain setup.")
    return data


def bound_vault() -> Path | None:
    value = load().get("vault")
    if value is None:
        return None
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError("Invalid vault binding. Run unibrain setup in your own terminal.")
    return Path(value).resolve()


def validate_location(root: Path) -> Path:
    root = root.expanduser().resolve()
    source = installation_root()
    if root.is_relative_to(source) or source.is_relative_to(root):
        raise ValueError("Choose a vault outside the UniBrain source checkout.")
    return root


def bind(root: Path, *, replace: bool = False) -> None:
    root = validate_location(root)
    if not (root / "_brain/manifest.json").is_file() or not (root / ".obsidian").is_dir():
        raise ValueError("Choose an initialized UniBrain Obsidian vault.")
    manifest = json.loads((root / "_brain/manifest.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("version") != 1:
        raise ValueError("The vault manifest is invalid.")
    existing = bound_vault()
    if existing is not None and existing != root and not replace:
        raise ValueError("This installation already has a vault. Use setup --rebind explicitly.")
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({**load(), "version": 1, "vault": str(root)}, indent=2) + "\n"
    if path.exists():
        fileio.replace(path.parent, path.name, payload)
    else:
        fileio.write_new(path.parent, path.name, payload)


def _app_name(path: Path) -> bool:
    name = path.name.lower()
    return name in {"obsidian", "obsidian.exe", "md.obsidian.obsidian"} or (
        name.startswith("obsidian") and name.endswith(".appimage")
    )


def obsidian() -> str | None:
    """Detect an app installation locally; a vault folder alone is not proof."""
    for command in ("Obsidian.exe", "obsidian"):
        if found := shutil.which(command):
            return found
    home = Path.home()
    candidates: list[Path] = []
    if sys.platform == "win32":
        for base, suffix in (
            (os.environ.get("LOCALAPPDATA"), "Programs/Obsidian/Obsidian.exe"),
            (os.environ.get("LOCALAPPDATA"), "Obsidian/Obsidian.exe"),
            (os.environ.get("PROGRAMFILES"), "Obsidian/Obsidian.exe"),
            (os.environ.get("PROGRAMFILES(X86)"), "Obsidian/Obsidian.exe"),
        ):
            if base:
                candidates.append(Path(base) / suffix)
    elif sys.platform == "darwin":
        candidates = [
            Path("/Applications/Obsidian.app/Contents/MacOS/Obsidian"),
            home / "Applications/Obsidian.app/Contents/MacOS/Obsidian",
        ]
    else:
        candidates = [
            Path("/opt/Obsidian/obsidian"),
            Path("/opt/obsidian/obsidian"),
            Path("/snap/bin/obsidian"),
            Path("/var/lib/flatpak/exports/bin/md.obsidian.Obsidian"),
            home / ".local/share/flatpak/exports/bin/md.obsidian.Obsidian",
        ]
    # Portable installs can be selected in the local setup wizard.
    custom = load().get("obsidian")
    if isinstance(custom, str) and _app_name(Path(custom)):
        candidates.append(Path(custom))
    return next((str(path) for path in candidates if path.is_file()), None)


def set_obsidian(path: Path) -> None:
    path = path.expanduser().resolve()
    if not path.is_file() or not _app_name(path):
        raise ValueError("Select the installed Obsidian executable, not a vault folder.")
    data = {**load(), "version": 1, "obsidian": str(path)}
    target = config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2) + "\n"
    if target.exists():
        fileio.replace(target.parent, target.name, payload)
    else:
        fileio.write_new(target.parent, target.name, payload)


def discover_obsidian() -> str | None:
    """Do broader Windows discovery during setup, then remember a verified executable."""
    if found := obsidian():
        return found
    if sys.platform != "win32":
        return None
    # Static script: registry values and shortcut targets are data, never executed.
    script = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$paths = @(
    Get-Process Obsidian | ForEach-Object { $_.Path }
    foreach ($hive in @('HKCU:', 'HKLM:', 'HKLM:\SOFTWARE\WOW6432Node')) {
        $base = if ($hive -like '*WOW6432Node') { $hive } else { "$hive\SOFTWARE" }
        $app = Get-ItemProperty "$base\Microsoft\Windows\CurrentVersion\App Paths\Obsidian.exe"
        if ($app) { $app.'(default)' }
        Get-ItemProperty "$base\Microsoft\Windows\CurrentVersion\Uninstall\*" |
            Where-Object { $_.DisplayName -eq 'Obsidian' } | ForEach-Object {
                if ($_.InstallLocation) { Join-Path $_.InstallLocation 'Obsidian.exe' }
                if ($_.DisplayIcon) { $_.DisplayIcon -replace ',\s*-?\d+$', '' }
            }
    }
    foreach ($hive in @('HKCU:', 'HKLM:')) {
        $protocol = Get-ItemProperty "$hive\Software\Classes\obsidian\shell\open\command"
        if ($protocol.'(default)' -match '^\s*"([^"]+)"') { $Matches[1] }
    }
    $shell = New-Object -ComObject WScript.Shell
    foreach ($folder in @(
        [Environment]::GetFolderPath('Programs'),
        [Environment]::GetFolderPath('CommonPrograms'),
        [Environment]::GetFolderPath('DesktopDirectory'),
        [Environment]::GetFolderPath('CommonDesktopDirectory')
    )) {
        if ($folder) {
            Get-ChildItem -LiteralPath $folder -Filter '*Obsidian*.lnk' -Recurse -File |
                ForEach-Object { $shell.CreateShortcut($_.FullName).TargetPath }
        }
    }
)
ConvertTo-Json -Compress -InputObject @($paths | Where-Object { $_ } | Select-Object -Unique)
"""
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
        paths = json.loads(result.stdout) if result.returncode == 0 else []
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    if not isinstance(paths, list):
        return None
    for value in paths:
        if not isinstance(value, str):
            continue
        path = Path(os.path.expandvars(value.strip().strip('"')))
        if path.is_absolute() and path.is_file() and _app_name(path):
            set_obsidian(path)
            return str(path.resolve())
    return None


def provision_discovery() -> None:
    """Generate local discovery files without publishing machine settings or private notes."""
    from brain.skills import registry

    root = installation_root()
    start = root / "docs/ai/START.md"
    if not start.is_file():
        return
    text = start.read_text(encoding="utf-8")
    marker = "<!-- UniBrain initialization -->"
    for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md"):
        previous = fileio.read_text(root, name)
        if previous is None:
            fileio.write_new(root, name, marker + "\n" + text)
        elif marker not in previous:
            fileio.replace(root, name, previous.rstrip() + "\n\n" + marker + "\n" + text)
    registry.sync(root)
