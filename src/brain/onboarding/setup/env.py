"""The machine as setup sees it: the only place setup reads the OS, home, PATH or processes.

Every setup step receives an ``Env``. ``Env.current()`` describes this machine; checks and
tests build one around a temporary home, so no probe ever reads the owner's real folders.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brain.kernel.io import fileio
from brain.onboarding.setup import local
from brain.onboarding.setup.local import read_settings, vault_in

SUPPORTED = ("darwin", "win32", "linux")


def open_url(url: str) -> None:
    """Open a link with the OS handler in the background, so a slow app never blocks setup."""
    import threading
    import webbrowser

    def launch() -> None:
        try:
            if sys.platform == "win32":
                os.startfile(url)
            else:
                webbrowser.open(url)
        except (OSError, webbrowser.Error):
            return  # the step stays unfinished and status says so

    threading.Thread(target=launch, name="unibrain-open", daemon=True).start()


def _processes() -> list[str]:
    """Executable paths of running processes; empty when the OS will not say."""
    import psutil  # type: ignore[import-untyped]  # no stubs in the lock file

    paths: list[str] = []
    try:
        for process in psutil.process_iter(["exe"]):
            exe = process.info.get("exe")
            if exe:
                paths.append(exe)
    except (OSError, psutil.Error):
        return []  # an unreadable process list only means "running" is unknown
    return paths


@dataclass(frozen=True)
class Env:
    platform: str
    home: Path
    source: Path
    """The UniBrain source checkout this installation runs from."""
    settings: Path
    """This installation's settings file (vault binding, Obsidian path)."""
    environ: Mapping[str, str] = field(default_factory=dict)
    which: Callable[[str], str | None] = lambda _name: None
    processes: Callable[[], list[str]] = list
    python: tuple[int, ...] = (3, 12, 0)
    system: Path = Path("/")
    """Where system folders such as /Applications or /opt start; a temporary folder in checks."""

    open_url: Callable[[str], None] = lambda _url: None
    """Hands a link (``obsidian://open``) to the OS; checks record it instead."""
    new_password: Callable[[Path], str | None] = lambda _vault: None
    """Asks the owner privately for a new master password; None when cancelled."""
    secret: Callable[[str, str], str | None] = lambda _kind, _subject: None
    """Asks the owner privately for a password or credential of ``kind`` about ``subject``."""
    confirm: Callable[[str, list[str]], bool] = lambda _operation, _lines: False
    """The owner's private Confirm click for an irreversible step; checks script it."""

    @classmethod
    def current(cls) -> Env:
        from brain.onboarding.setup.private_input import ask_new_password, ask_secret, confirm

        return cls(
            platform=sys.platform,
            home=Path.home(),
            source=local.installation_root(),
            settings=local.config_path(),
            environ=dict(os.environ),
            which=shutil.which,
            processes=_processes,
            python=tuple(sys.version_info[:3]),
            open_url=open_url,
            new_password=ask_new_password,
            secret=ask_secret,
            confirm=confirm,
        )

    def folder(self, variable: str, default: Path) -> Path:
        """An environment-variable folder, such as APPDATA, or its usual default."""
        value = self.environ.get(variable)
        return Path(value) if value else default

    def read_settings(self) -> dict[str, Any]:
        return read_settings(self.settings)

    def write_settings(self, values: dict[str, Any]) -> None:
        """Merge ``values`` into this installation's settings file."""
        payload = json.dumps({**self.read_settings(), **values, "version": 1}, indent=2) + "\n"
        folder = self.settings.parent
        folder.mkdir(parents=True, exist_ok=True)
        if self.settings.exists():
            fileio.replace(folder, self.settings.name, payload)
        else:
            fileio.write_new(folder, self.settings.name, payload)

    def bound_vault(self) -> Path | None:
        return vault_in(self.read_settings())
