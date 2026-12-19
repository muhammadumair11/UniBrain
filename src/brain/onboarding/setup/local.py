"""This installation: its source checkout, its settings file and the one vault bound to it.

Light on purpose: every command reads the binding through here. Tests and reference captures
replace ``config_path`` (and the other functions) as module attributes, so callers look them
up at call time.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from brain.kernel.blocks.digest import sha256_text


def installation_root() -> Path:
    """The UniBrain source checkout this installation runs from."""
    return Path(__file__).resolve().parents[4]


def config_path() -> Path:
    name = Path("UniBrain/installations") / f"{sha256_text(str(installation_root()))[:20]}.json"
    if sys.platform != "win32":
        return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / name
    process = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / name
    # A packaged Python (such as the Microsoft Store one) may redirect LOCALAPPDATA. A binding
    # made in the real profile is reused rather than starting setup again or copying it.
    profile = Path.home() / "AppData/Local" / name
    if profile != process and not _settings_exist(process) and _settings_exist(profile):
        return profile
    return process


def _settings_exist(path: Path) -> bool:
    return path.exists() or path.with_suffix(".pending.json").exists()


def read_settings(path: Path) -> dict[str, Any]:
    """A settings file: empty until setup writes it, refused when damaged."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        data = None
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("Invalid installation settings. Repair them with unibrain setup.")
    return data


def load() -> dict[str, Any]:
    return read_settings(config_path())


def vault_in(settings: dict[str, Any]) -> Path | None:
    value = settings.get("vault")
    if value is None:
        return None
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError("Invalid vault binding. Run unibrain setup in your own terminal.")
    return Path(value).resolve()


def bound_vault() -> Path | None:
    return vault_in(load())


def validate_location(root: Path) -> Path:
    root = root.expanduser().resolve()
    source = installation_root()
    if root.is_relative_to(source) or source.is_relative_to(root):
        raise ValueError("Choose a vault outside the UniBrain source checkout.")
    return root


def cli_command(source: Path) -> str:
    """How a shell runs UniBrain from this checkout, for generated commands and hooks.

    The installers put the program in ``.brain-runtime`` and may install ``uv`` only for their
    own run, so that program is used when present; otherwise ``uv run --project``.
    """
    import shlex
    import sys

    folder = "Scripts" if sys.platform == "win32" else "bin"
    name = "unibrain.exe" if sys.platform == "win32" else "unibrain"
    installed = source / ".brain-runtime" / folder / name
    if installed.is_file():
        return shlex.quote(str(installed))
    return f"uv run --project {shlex.quote(str(source))} unibrain"
