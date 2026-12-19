"""Capture today's engine behaviour as reference data for later comparison.

Writes JSON files into an output folder (default ``reference/``, local, never committed):

* ``commands.json``: every registered command with its metadata and input schema.
* ``policy_matrix.json``: the write-policy decision for each type, operation, actor,
  autonomy and privacy setting.
* ``types.json``: ``types NAME`` and ``template NAME`` (markdown and JSON) for every type.
* ``session.json``: a scripted sequence of commands on a throwaway vault, including invalid
  writes and an undo, with each request and its full response envelope.
* ``dispatch.json``, ``cli.json`` and ``registry.json``: the command pipeline, CLI cases and
  every command's flags and signature, from ``capture_behaviour.py``.
* ``context.json``: how session role, draft, task and consent reach writes, through the command
  pipeline, from ``capture_context.py``.
* ``policy_paths.json``: write-policy outcomes for roles, delegation, red lines, safeguards,
  grants and draft sessions, from ``capture_policy.py``.

Run with ``uv run python tools/capture_reference.py [--out FOLDER]`` and compare two captures
with ``tools/compare_reference.py``. It never touches the owner's vault or installation settings:
everything runs in a temporary folder with the setup gate bypassed.
"""

from __future__ import annotations

import argparse
import itertools
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ACTORS = ("owner", "ai:test", "import:test")
AUTONOMY = ("review", "field")
PRIVACY = ("open", "strict")
IDEA_TITLE = "Test the smallest version first"


def _dump(out: Path, name: str, data: Any) -> None:
    out.mkdir(parents=True, exist_ok=True)
    path = out / name
    path.write_text(json.dumps(data, indent=2, sort_keys=True, default=str) + "\n")
    print(f"wrote {path}")


def capture_commands(out: Path) -> None:
    import brain.interfaces.declarations  # noqa: F401 - registers the local commands
    from brain.app import registry
    from brain.app.schema import input_schema

    rows = {
        name: {
            "description": cmd.description,
            "example": cmd.example,
            "requires_confirmation": cmd.requires_confirmation,
            "private_input": cmd.private_input,
            "input_schema": input_schema(cmd),
        }
        for name, cmd in sorted(registry.engine_commands().items())
    }
    local = {
        name: {"description": cmd.description}
        for name, cmd in sorted(registry.local_commands().items())
    }
    _dump(out, "commands.json", {"commands": rows, "local_commands": local})


def capture_policy(out: Path, vault: Path) -> None:
    from brain.agency.rules import decide
    from brain.kernel.types import OPERATIONS
    from brain.kernel.types.resolve import load_registry

    registry = load_registry(vault)
    matrix = []
    for type_name in sorted(registry.types):
        typedef = registry.types[type_name]
        combos = itertools.product((*OPERATIONS, "rename"), ACTORS, AUTONOMY, PRIVACY)
        for op, actor, autonomy, privacy in combos:
            action = decide(typedef, op, actor, autonomy=autonomy, privacy=privacy)
            matrix.append(
                {
                    "type": type_name,
                    "layer": typedef.layer.value,
                    "seat": typedef.seat,
                    "op": op,
                    "actor": actor,
                    "autonomy": autonomy,
                    "privacy": privacy,
                    "decision": action.value,
                }
            )
    _dump(out, "policy_matrix.json", matrix)


def capture_types(out: Path, vault: Path) -> None:
    from brain.app.bus import dispatch
    from brain.app.session import Session
    from brain.kernel.types.resolve import load_registry

    session = Session(vault, "ai:test")
    result: dict[str, Any] = {"types": dispatch(session, "types", {})}
    for name in sorted(load_registry(vault).types):
        result[name] = {
            "describe": dispatch(session, "types", {"type_name": name}),
            "markdown": dispatch(session, "template", {"type_name": name}),
            "json": dispatch(session, "template", {"type_name": name, "format": "json"}),
        }
    _dump(out, "types.json", result)


def _invalid_writes() -> list[dict[str, Any]]:
    return [
        {"type": "idea", "title": "No statement"},
        {"type": "idea", "title": "Bad kind", "statement": "x", "kind": "nonsense"},
        {"type": "nonexistent", "title": "Unknown type"},
        {"type": "task", "title": "Bad date", "due": "next tuesday"},
        {"type": "idea", "title": "Extra field", "statement": "x", "made_up": 1},
    ]


def _script() -> list[tuple[str, str, dict[str, Any]]]:
    idea = {
        "type": "idea",
        "title": IDEA_TITLE,
        "statement": "Testing the smallest useful version first finds problems early.",
    }
    value = {"type": "value", "title": "Learning", "statement": "Learning matters to me."}
    invalid = [("ai:test", "write", {"content": c, "dry_run": True}) for c in _invalid_writes()]
    return [
        ("ai:test", "session_start", {}),
        *invalid,
        ("ai:test", "write", {"content": idea}),
        ("ai:test", "find", {"query": "smallest"}),
        ("ai:test", "read", {"ref": IDEA_TITLE, "depth": "full"}),
        ("ai:test", "context", {"query": "testing", "purpose": "planning"}),
        ("ai:test", "append", {"ref": IDEA_TITLE, "heading": "Notes", "text": "First note."}),
        ("ai:test", "undo", {"change_id": "<previous>"}),
        ("ai:test", "read", {"ref": IDEA_TITLE, "depth": "full"}),
        ("ai:test", "history", {"ref": IDEA_TITLE, "limit": 5}),
        ("ai:test", "write", {"content": value}),
        ("ai:test", "review list", {}),
        ("ai:test", "permissions show", {}),
        ("ai:test", "check", {}),
        ("owner", "write", {"content": value}),
        ("owner", "history", {"ref": "Learning", "limit": 5}),
    ]


def capture_session(out: Path, vault: Path) -> None:
    from brain.app.bus import dispatch
    from brain.app.session import Session

    sessions = {actor: Session(vault, actor, persistent=True) for actor in ("ai:test", "owner")}
    steps: list[dict[str, Any]] = []
    previous: str | None = None
    for actor, name, arguments in _script():
        args = dict(arguments)
        if args.get("change_id") == "<previous>":
            args["change_id"] = previous or ""
        result = dispatch(sessions[actor], name, dict(args))
        if name == "review list" and result["ok"]:
            # These two proposals can share a timestamp. Snapshot their contents by operation.
            result["data"].sort(key=lambda row: row["op"])
        previous = result["change_id"] or previous
        steps.append({"actor": actor, "command": name, "arguments": args, "result": result})
    note = "Change IDs and timestamps differ between runs."
    _dump(out, "session.json", {"note": note, "steps": steps})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture engine reference data.")
    parser.add_argument("--out", type=Path, default=ROOT / "reference")
    parser.add_argument(
        "--part",
        choices=("all", "main", "policy-paths"),
        default="all",
        help="policy-paths is the slow part; tests run it beside the rest (main)",
    )
    parser.add_argument(
        "--shard",
        default="1/1",
        help="with --part policy-paths: run the K-th of N slices of its cases (K/N)",
    )
    options = parser.parse_args(argv)
    number, total = (int(x) for x in options.shard.split("/"))
    out, part = options.out.resolve(), options.part
    sys.path.insert(0, str(ROOT / "src"))
    from brain.onboarding import gate, vault
    from brain.onboarding.setup import clients, discovery, local

    with tempfile.TemporaryDirectory(prefix="unibrain-reference-") as temp:
        target = Path(temp) / "vault"
        shutil.copytree(vault.TEMPLATE_ROOT, target)
        # Isolate from the owner's real installation and bypass the setup gate.
        local.config_path = lambda: Path(temp) / "local" / "install.json"  # type: ignore[assignment]
        discovery.obsidian_app = lambda *_: None  # same on every machine
        # A fixed set of AI clients, never the owner's own (doctor reports each one).
        fake = Path(temp) / "clients"
        clients.detected = lambda *_: {
            "claude-code": fake / ".claude.json",
            "claude-desktop": fake / "claude_desktop_config.json",
            "codex": fake / "config.toml",
        }
        real_gate = gate.check
        gate.check = lambda *_, **__: None  # type: ignore[assignment]
        sys.path.insert(0, str(ROOT / "tools"))
        if part != "main":
            import capture_policy as policy_paths

            captured = policy_paths.capture(target.resolve(), (number, total))
            _dump(out, "policy_paths.json", captured)
            if part == "policy-paths":
                return 0
            shutil.rmtree(target)  # the rest starts from a fresh copy, as before
            shutil.copytree(vault.TEMPLATE_ROOT, target)
        capture_commands(out)
        capture_policy(out, target)
        capture_types(out, target)
        capture_session(out, target)
        import capture_behaviour
        from capture_setup import _clean

        _dump(
            out,
            "dispatch.json",
            _clean(capture_behaviour.capture_dispatch(target, real_gate), target.parent),
        )
        _dump(out, "cli.json", _clean(capture_behaviour.capture_cli(target), target.parent))
        _dump(out, "registry.json", capture_behaviour.capture_registry(target))
        import capture_context

        fresh = Path(temp) / "context-vault"
        shutil.copytree(vault.TEMPLATE_ROOT, fresh)
        local.bound_vault = lambda: fresh.resolve()  # type: ignore[assignment]
        _dump(out, "context.json", capture_context.capture(fresh.resolve()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
