"""Read-only health report for the machine and the vault.

`check` asks whether the notes are healthy. `doctor` asks whether UniBrain can run here: the
Python version, the libraries, SQLite full-text search, git, the vault's engine folder, its
types, rulebook and index, the embedding model that meaning search requires, where the vault
lives and which AI clients are connected to it. It writes nothing and never refreshes the
index.
"""

import contextlib
import importlib.util
import json
import shutil
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ruamel.yaml.error import YAMLError

from brain.history import asset_journal
from brain.history.gitbatch import network_file_system
from brain.index import rulebook
from brain.index.rulebook import RulebookError
from brain.index.store import fts5_available, index_path
from brain.kernel.types import TypeRegistryError
from brain.kernel.types.resolve import load_registry
from brain.meaning.embed import MeaningUnavailable, configured_model, load_model
from brain.onboarding.setup import clients
from brain.onboarding.setup.env import Env

Status = Literal["ok", "warning", "problem"]

MIN_PYTHON = (3, 12)
REQUIRED_MODULES = ("cryptography", "fastembed", "jsonschema", "ruamel.yaml")
MANIFEST = "_brain/manifest.json"


@dataclass(frozen=True)
class Finding:
    """One line of the report: what was checked, how it stands, and how to fix it."""

    name: str
    status: Status
    detail: str
    fix: str = ""


def _installed(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except ModuleNotFoundError:
        return False


def environment() -> list[Finding]:
    """Checks that do not need a vault."""
    found = []
    version = ".".join(str(part) for part in sys.version_info[:3])
    if sys.version_info[:2] >= MIN_PYTHON:
        found.append(Finding("python", "ok", f"Python {version}"))
    else:
        found.append(
            Finding(
                "python",
                "problem",
                f"Python {version} is older than 3.12.",
                "Run UniBrain through uv, which installs a supported Python.",
            )
        )
    missing = [module for module in REQUIRED_MODULES if not _installed(module)]
    if missing:
        found.append(
            Finding(
                "libraries",
                "problem",
                "Missing: " + ", ".join(missing) + ".",
                "Run `uv sync` in the UniBrain folder.",
            )
        )
    else:
        found.append(Finding("libraries", "ok", "Required libraries are installed."))
    if _installed("mcp"):
        found.append(Finding("mcp", "ok", "The MCP server is available."))
    else:
        found.append(
            Finding(
                "mcp",
                "warning",
                "The MCP server is unavailable, so AI apps cannot connect.",
                "Run `uv sync --extra mcp`.",
            )
        )
    if fts5_available():
        found.append(Finding("sqlite", "ok", f"SQLite {sqlite3.sqlite_version} with FTS5."))
    else:
        found.append(
            Finding(
                "sqlite",
                "problem",
                "This SQLite has no full-text search (FTS5), so find and context cannot work.",
                "Run UniBrain through uv, whose Python includes FTS5.",
            )
        )
    if shutil.which("git"):
        found.append(Finding("git", "ok", "git is installed."))
    else:
        found.append(
            Finding(
                "git",
                "warning",
                "git is not installed, so batched history commits are unavailable.",
                "Install git from git-scm.com.",
            )
        )
    return found


def _manifest(root: Path) -> Finding:
    path = root / MANIFEST
    if not path.is_file():
        return Finding(
            "manifest",
            "warning",
            "No manifest, so reset cannot restore this vault to its template.",
            "Vaults made with `unibrain create` have one; others can ignore this.",
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return Finding(
            "manifest", "problem", f"{MANIFEST} cannot be read.", "Restore it from git or a backup."
        )
    if not isinstance(data, dict) or data.get("version") != 1:
        return Finding(
            "manifest",
            "problem",
            "Unsupported vault manifest version.",
            "Run `unibrain manage_status` to review recovery options.",
        )
    files = data.get("files")
    count = len(files) if isinstance(files, dict) else 0
    return Finding("manifest", "ok", f"Template manifest lists {count} files.")


def _index(root: Path) -> Finding:
    path = index_path(root)
    if not path.is_file():
        return Finding(
            "index",
            "warning",
            "No search index yet. It is built on the first search.",
            "Run `unibrain index rebuild` to build it now.",
        )
    # immutable=1 opens without locks or journal files, so the check cannot change the vault.
    uri = f"{path.absolute().as_uri()}?mode=ro&immutable=1"
    try:
        with contextlib.closing(sqlite3.connect(uri, uri=True)) as db:
            (count,) = db.execute("SELECT count(*) FROM notes").fetchone()
    except sqlite3.Error as exc:
        return Finding(
            "index",
            "problem",
            f"The search index cannot be read ({exc}).",
            "Run `unibrain index rebuild`.",
        )
    return Finding("index", "ok", f"{count} notes indexed.")


def _meaning(root: Path, *, cached_only: bool = False) -> Finding:
    """Meaning search has no fallback: the configured embedding model must load."""
    try:
        model = configured_model(root)
        embedder = load_model(model, cached_only=True) if cached_only else load_model(model)
    except (OSError, UnicodeError, YAMLError):
        return Finding(
            "meaning",
            "problem",
            "Cannot read the search model settings.",
            "Check access to _brain/meaning.yaml and its YAML syntax.",
        )
    except MeaningUnavailable as exc:
        return Finding("meaning", "problem", exc.reason, exc.fix)
    return Finding("meaning", "ok", f"Meaning search runs on {embedder.name}.")


def _clients(root: Path, env: Env) -> list[Finding]:
    found = []
    needles = {str(root), json.dumps(str(root))[1:-1]}
    for name, config in sorted(clients.detected(env).items()):
        try:
            text = config.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        # MCP is optional (D3): AI clients with a shell use the CLI through setup's
        # client-connect step, so a missing MCP entry is not a warning.
        if any(needle in text for needle in needles):
            detail = f"{name} has UniBrain's MCP server registered for this vault."
        else:
            detail = (
                f"{name} is installed. It uses UniBrain through the CLI; the MCP server is "
                "optional (`unibrain clients propose NAME`)."
            )
        found.append(Finding(f"client:{name}", "ok", detail))
    return found


def vault(root: Path, env: Env | None = None, *, cached_only: bool = False) -> list[Finding]:
    """Checks for one vault. Reads files only; client settings are found through ``env``."""
    if not root.is_dir():
        return [
            Finding(
                "vault",
                "problem",
                f"{root} is not a folder.",
                "Run `unibrain manage_status` to locate or reconnect your vault.",
            )
        ]
    found = []
    if (root / "_brain").is_dir():
        found.append(Finding("vault", "ok", f"UniBrain vault at {root}."))
    else:
        found.append(
            Finding(
                "vault",
                "warning",
                f"{root} has no _brain folder yet.",
                "Run `unibrain create` for a full vault. The first write also creates this folder.",
            )
        )
    found.append(_manifest(root))
    if asset_journal.pending(root):
        found.append(
            Finding(
                "transaction",
                "warning",
                "An interrupted transaction needs recovery.",
                "Preview document recover before making any more edits.",
            )
        )
    try:
        registry = load_registry(root)
    except TypeRegistryError as exc:
        found.append(
            Finding("types", "problem", str(exc), "Correct the named type file in _brain/types.")
        )
    else:
        origin = "vault" if (root / "_brain" / "types").is_dir() else "built-in"
        found.append(Finding("types", "ok", f"{len(registry.types)} {origin} types load."))
    try:
        rules = rulebook.load(root)
    except RulebookError as exc:
        found.append(
            Finding(
                "rulebook",
                "problem",
                str(exc),
                "Correct _brain/rules/weights.yaml or delete it to use the built-in rulebook.",
            )
        )
    else:
        found.append(
            Finding("rulebook", "ok", f"Rulebook {rules.version} (status: {rules.status}).")
        )
    found.append(_index(root))
    found.append(_meaning(root, cached_only=cached_only))
    share = network_file_system(root)
    if share:
        found.append(
            Finding(
                "location",
                "warning",
                f"The vault is on a network share ({share}), which is slow and can corrupt git.",
                "Keep the vault on a local disk and connect other machines through the engine.",
            )
        )
    else:
        found.append(Finding("location", "ok", "The vault is on a local disk."))
    if (root / ".git").exists():
        found.append(Finding("history", "ok", "The vault is a git repository."))
    else:
        found.append(
            Finding(
                "history",
                "warning",
                "The vault is not a git repository yet, so changes are not committed.",
                "Run `unibrain commit --init`.",
            )
        )
    found.extend(_clients(root, env or Env.current()))
    return found


def diagnose(root: Path | None) -> list[Finding]:
    """The whole report: the environment, then the vault if one is given."""
    return environment() + (vault(root) if root is not None else [])
