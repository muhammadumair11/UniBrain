"""Where Obsidian and vaults usually are on Windows."""

import json
import subprocess
from pathlib import Path

from brain.onboarding.setup.env import Env


def _local(env: Env) -> Path:
    return env.folder("LOCALAPPDATA", env.home / "AppData/Local")


def obsidian_apps(env: Env) -> list[Path]:
    found = [
        _local(env) / "Programs/Obsidian/Obsidian.exe",
        _local(env) / "Obsidian/Obsidian.exe",
    ]
    for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)"):
        if base := env.environ.get(variable):
            found.append(Path(base) / "Obsidian/Obsidian.exe")
    return found


def install_command(env: Env) -> str | None:
    """How to install Obsidian here with a package manager, if one is available."""
    return "winget install --id Obsidian.Obsidian --exact" if env.which("winget") else None


def obsidian_lists(env: Env) -> list[Path]:
    return [env.folder("APPDATA", env.home / "AppData/Roaming") / "obsidian/obsidian.json"]


def documents(env: Env) -> Path:
    return env.home / "Documents"


def vault_roots(env: Env) -> list[tuple[Path, int]]:
    """Folders to scan for vaults, each with how many levels to look down."""
    onedrive = env.folder("OneDrive", env.home / "OneDrive")
    return [
        (env.home / "iCloudDrive/iCloud~md~obsidian", 1),
        (documents(env), 2),
        (onedrive / "Documents", 2),
        (onedrive, 1),
        (env.home / "Dropbox", 2),
        (env.home / "Desktop", 1),
        (env.home, 1),
    ]


def registered_obsidian() -> list[str]:
    """Obsidian paths that Windows knows of: process, registry, URL handler and shortcuts.

    Slow (PowerShell), so only setup asks; the paths are data and are checked by the caller.
    """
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
        return []
    if not isinstance(paths, list):
        return []
    return [value for value in paths if isinstance(value, str)]
