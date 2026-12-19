"""Keep a test session off the owner's machine.

Before any test runs, the session fingerprints what UniBrain could touch on this computer (the
checkout's client guides and skills, UniBrain's own settings folder, the AI clients' settings),
then points HOME and the configuration folders at a temporary folder. When the session ends it
fingerprints the real machine again; any difference fails the run, whatever the tests said.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import ClassVar

REPO = Path(__file__).resolve().parents[2]
MARK = "UNIBRAIN_TEST_HOME"
MOVED = (
    "HOME",
    "USERPROFILE",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_STATE_HOME",
    "APPDATA",
    "LOCALAPPDATA",
)
CLIENT_FILES = (
    ".codex/config.toml",
    ".config/opencode/opencode.json",
    ".gemini/settings.json",
    "Library/Application Support/Claude/claude_desktop_config.json",
    "AppData/Roaming/Claude/claude_desktop_config.json",
)
# ~/.claude.json changes while Claude Code runs; only UniBrain's server names in it matter.
SERVER_NAMES = re.compile(r'"(?:uni)?brain_[0-9a-f]*"')


class Real:
    """The owner's machine as it was before the session moved HOME."""

    home: Path | None = None
    config: Path | None = None
    before: str | None = None
    scratch: Path | None = None
    tracked: ClassVar[dict[str, tuple[int, int]]] = {}


def config_root(home: Path) -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local")) / "UniBrain"
    return Path(os.environ.get("XDG_CONFIG_HOME", home / ".config")) / "UniBrain"


def fingerprint(home: Path, config: Path) -> str:
    digest = hashlib.sha256()

    def add(path: Path) -> None:
        if path.is_file():
            stat = path.stat()
            signature = (stat.st_mtime_ns, stat.st_size)
            # A running local server/tunnel can append its log during an isolated test.
            # Keep its presence guarded; its timestamps/size are not configuration state.
            if path.parent == config and path.suffix in {".log", ".out", ".err"}:
                signature = (0, 0)
            if Real.before is None:
                Real.tracked[str(path)] = signature
            elif Real.tracked.get(str(path)) != signature:
                print(f"Test isolation guard: changed {path}", file=sys.stderr)
            digest.update(f"{path}|{signature[0]}|{signature[1]}\n".encode())

    for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md"):
        add(REPO / name)
    for folder in (REPO / ".claude/skills", REPO / ".agents/skills", REPO / ".gemini", config):
        if folder.is_dir():
            for path in sorted(folder.rglob("*")):
                add(path)
    for name in CLIENT_FILES:
        add(home / name)
    claude = home / ".claude.json"
    if claude.is_file():
        names = sorted(SERVER_NAMES.findall(claude.read_text(encoding="utf-8", errors="replace")))
        digest.update("|".join(names).encode())
    return digest.hexdigest()


def isolate() -> None:
    """Move HOME and the configuration folders; only the first process of a run does this."""
    if os.environ.get(MARK):
        return
    Real.home = Path.home()
    Real.config = config_root(Real.home)
    Real.before = fingerprint(Real.home, Real.config)
    Real.scratch = Path(tempfile.mkdtemp(prefix="unibrain-tests-")).resolve()
    if sys.platform != "win32" and "UV_CACHE_DIR" not in os.environ:
        os.environ["UV_CACHE_DIR"] = str(Real.home / ".cache/uv")
    for name in MOVED:
        folder = Real.scratch / name.lower()
        folder.mkdir()
        os.environ[name] = str(folder)
    os.environ[MARK] = str(Real.scratch)


def untouched() -> bool | None:
    """True when the real machine is as it was; None in a process that did not isolate."""
    if Real.home is None or Real.config is None:
        return None
    same = fingerprint(Real.home, Real.config) == Real.before
    if Real.scratch is not None:
        shutil.rmtree(Real.scratch, ignore_errors=True)
    return same
