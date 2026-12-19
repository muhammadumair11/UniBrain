"""Capture how UniBrain edits AI-client settings, before part 3 of P6 moves that code.

Writes ``clients.json`` into the output folder (default ``reference/``):

* ``prepare``: the MCP entry each client (Claude Desktop, Claude Code, Codex, OpenCode) would
  get, for an empty, unrelated, already-connected and conflicting settings file.
* ``permissions``: the ask-before-send rules written into a vault's ``.claude/settings.json``
  and ``opencode.json``, approved and declined, with OpenCode's special cases.
* ``proposals``: the client connection plan for chat review, and its checks at approval.
* ``guides``: the guide files and skills written into a source checkout.
* ``doctor``: the vault health findings, including the connected-client check.

Every file lives in a temporary folder; client detection is replaced by temporary paths, so no
real client settings, checkout or vault are read or changed. Run with
``uv run python tools/capture_clients.py [--out FOLDER]``; compare with ``compare_reference.py``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from capture_setup import PASSWORD, _clean, _outcome, _tree  # noqa: E402

CLIENTS = ("claude-desktop", "claude-code", "codex", "opencode")


def _modules() -> dict[str, Any]:
    """Where the client code lives (it moves in part 3 of P6)."""
    from brain.onboarding.setup import client_plans as proposals
    from brain.onboarding.setup import clients, guides, health

    return {"clients": clients, "proposals": proposals, "guides": guides, "health": health}


@contextmanager
def _detected(found: dict[str, Path]) -> Iterator[None]:
    clients = _modules()["clients"]
    saved = clients.detected
    clients.detected = lambda *_: dict(found)
    try:
        yield
    finally:
        clients.detected = saved


def _vault(temp: Path, name: str) -> Path:
    from brain.onboarding import vault

    root = temp / name
    vault.create(root, vault.TEMPLATE_ROOT, "Reference Owner", PASSWORD)
    return root


def _clean_all(value: Any, temp: Path) -> Any:
    text = json.dumps(_clean(value, temp)).replace(sys.executable, "<python>")
    # Entry names hash the temporary vault path, which differs on every run.
    return json.loads(re.sub(r"\b(unibrain|brain)_[0-9a-f]{8}\b", r"\1_<key>", text))


def capture_prepare(temp: Path) -> dict[str, Any]:
    clients = _modules()["clients"]
    root = _vault(temp, "prepare-vault")
    starts: dict[str, Callable[[str], str | None]] = {
        "empty": lambda client: None,
        "unrelated": lambda client: (
            '[other]\nkey = "value"\n' if client == "codex" else '{"theme": "dark"}\n'
        ),
    }
    rows: dict[str, Any] = {}
    for client in CLIENTS:
        name = "config.toml" if client == "codex" else "settings.json"
        for start, content in starts.items():
            folder = temp / f"prepare-{client}-{start}"
            folder.mkdir()
            path = folder / name
            if (text := content(client)) is not None:
                path.write_text(text, encoding="utf-8", newline="\n")
            first = _outcome(partial(clients.prepare, path, root, client))
            if first.get("result"):
                path.write_text(first["result"]["updated"], encoding="utf-8", newline="\n")
            again = _outcome(partial(clients.prepare, path, root, client))
            rows[f"{client} {start}"] = {"first": first, "again": again}
        folder = temp / f"prepare-{client}-conflict"
        folder.mkdir()
        path = folder / name
        key = "unibrain_" + clients.digest(str(root))[:8]
        path.write_text(
            f'[mcp_servers.{key}]\ncommand = "other"\n'
            if client == "codex"
            else json.dumps({"mcp" if client == "opencode" else "mcpServers": {key: {"x": 1}}})
        )
        rows[f"{client} conflict"] = _outcome(partial(clients.prepare, path, root, client))
    rows["command"] = clients.command(root, "opencode")
    rows["ask_rules"] = clients.ask_rules(root)
    return rows


def capture_permissions(temp: Path) -> dict[str, Any]:
    clients = _modules()["clients"]
    rows: dict[str, Any] = {}

    def run(name: str, answer: bool, opencode: str | None = None) -> None:
        root = _vault(temp, f"perm-{name}")
        if opencode is not None:
            (root / "opencode.json").write_text(opencode, newline="\n")
        asked: list[str] = []

        def ask(path: Path, patch: str) -> bool:
            asked.append(f"{path.relative_to(root).as_posix()}\n{patch}")
            return answer

        outcome = _outcome(lambda: clients.update_permissions(root, ask=ask))
        files = {
            k: v
            for k, v in _tree(root).items()
            if k.startswith((".claude/settings", "opencode.json"))
        }
        backups = sorted(p.name.split(".brain-backup-")[0] for p in root.glob("*.brain-backup-*"))
        rows[name] = {"outcome": outcome, "asked": asked, "files": files, "backups": backups}

    run("approved", True)
    run("declined", False)
    run("legacy permissions key", True, '{"permissions": {}}\n')
    run("one permission for all", True, '{"permission": "ask"}\n')
    run("overlapping deny", True, '{"permission": {"gmail_*": "deny", "slack_*send*": "allow"}}\n')
    run("existing file kept", True, '{"model": "x", "permission": {"bash": "ask"}}\n')
    return rows


def capture_proposals(temp: Path) -> dict[str, Any]:
    mods = _modules()
    proposals, clients = mods["proposals"], mods["clients"]
    root = _vault(temp, "proposal-vault")
    config = temp / "proposal-client" / "settings.json"
    config.parent.mkdir()
    config.write_text('{"theme": "dark"}\n', newline="\n")
    rows: dict[str, Any] = {}
    with _detected({"claude-code": config}):
        rows["unknown client"] = _outcome(lambda: proposals.plan(root, "nope"))
        rows["not detected"] = _outcome(lambda: proposals.plan(root, "codex"))
        change = proposals.plan(root, "claude-code")
        rows["plan"] = {"path": change.path, "before": change.before, "after": change.after}
        target, prepared = proposals.validate(root, [change])
        rows["validate"] = {"target": str(target), "patch": prepared["patch"]}
        config.write_text('{"theme": "light"}\n', newline="\n")
        rows["changed after preview"] = _outcome(lambda: proposals.validate(root, [change]))
        rows["two plans"] = _outcome(lambda: proposals.validate(root, [change, change]))
        # Read with newlines untouched, as the engine does: Path.read_text() would translate them.
        with config.open(encoding="utf-8", newline="") as handle:
            current = handle.read()
        clients.save(config.parent, config.name, current, '{"saved": true}\n')
        rows["saved"] = config.read_text()
        rows["save stale"] = _outcome(
            lambda: clients.save(config.parent, config.name, "old", "{}\n")
        )
    return rows


def capture_guides(temp: Path) -> dict[str, Any]:
    mods = _modules()
    checkout = temp / "checkout"
    (checkout / "docs/ai").mkdir(parents=True)
    (checkout / "docs/ai/START.md").write_text(
        (ROOT / "docs/ai/START.md").read_text(encoding="utf-8"), encoding="utf-8", newline="\n"
    )
    (checkout / "skills/demo").mkdir(parents=True)
    (checkout / "skills/demo/SKILL.md").write_text("---\nname: demo\n---\nDemo.\n")
    (checkout / "CLAUDE.md").write_text("Owner text.\n")
    from brain.onboarding.setup.env import Env

    env = Env(platform="darwin", home=temp / "home", source=checkout, settings=temp / "s.json")

    def provision() -> None:
        mods["guides"].provision(env)

    first = _outcome(provision)
    after_first = _tree(checkout)
    second = _outcome(provision)
    return {
        "first": first,
        "files": after_first,
        "second": second,
        "unchanged by rerun": after_first == _tree(checkout),
    }


def capture_doctor(temp: Path) -> dict[str, Any]:
    health = _modules()["health"]
    root = _vault(temp, "doctor-vault")
    connected = temp / "doctor-client" / "connected.json"
    connected.parent.mkdir()
    connected.write_text(json.dumps({"mcpServers": {"x": {"args": [str(root)]}}}))
    other = temp / "doctor-client" / "other.json"
    other.write_text("{}")
    with _detected({"claude-code": connected, "codex": other}):
        found = [f.__dict__ for f in health.vault(root)]
        missing = [f.__dict__ for f in health.vault(temp / "no-such-vault")]
    return {"vault": found, "missing": missing}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "reference")
    out = parser.parse_args().out
    with tempfile.TemporaryDirectory(prefix="unibrain-reference-") as name:
        temp = Path(name).resolve()
        data = {
            "prepare": capture_prepare(temp),
            "permissions": capture_permissions(temp),
            "proposals": capture_proposals(temp),
            "guides": capture_guides(temp),
            "doctor": capture_doctor(temp),
        }
        data = _clean_all(data, temp)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "clients.json"
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
