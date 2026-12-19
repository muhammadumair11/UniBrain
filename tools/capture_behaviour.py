"""Reference cases for the command pipeline and the CLI, used by ``capture_reference.py``.

``dispatch.json`` covers each branch of command dispatch: availability, the setup gate, input
validation, response size, chat consent, edit visibility, the gardener budget and the
"session not started" warning. ``cli.json`` covers argument parsing quirks and the CLI's own
routing (owner-only commands, maintenance rerouting for AI callers, global option checks).
"""

from __future__ import annotations

import contextlib
import io
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch

IDEA = "Test the smallest version first"


def _api() -> tuple[Any, Callable[..., Any]]:
    """The two engine entry points every case uses; the one place to update after moves."""
    from brain.app.bus import dispatch
    from brain.app.session import Session

    return Session, dispatch


def _session_view(session: Any) -> dict[str, Any]:
    return {
        "started": session.started,
        "garden_remaining": session.garden_remaining,
        "garden_receipts": list(session.garden_receipts),
    }


def _dispatch_cases(vault: Path) -> list[tuple[str, dict[str, Any], str, dict[str, Any]]]:
    """(label, session options, command, arguments)."""
    ai: dict[str, Any] = {"actor": "ai:test"}
    owner: dict[str, Any] = {"actor": "owner"}
    fresh: dict[str, Any] = {"actor": "ai:test", "persistent": True}
    garden: dict[str, Any] = {"actor": "ai:test", "persistent": True, "role": "gardener"}
    record = {"type": "idea", "title": "Garden idea", "statement": "Small steps compound."}
    return [
        ("unknown command", ai, "no such command", {}),
        ("private input as ai", ai, "secret init", {}),
        ("private input as owner", owner, "secret init", {"max_bytes": 1024}),
        ("missing argument", ai, "read", {}),
        ("extra argument", ai, "types", {"bogus": 1}),
        ("wrong type", ai, "history", {"ref": IDEA, "limit": "five"}),
        ("integral float", ai, "history", {"ref": IDEA, "limit": 2.0}),
        ("max_bytes below minimum", ai, "types", {"max_bytes": 10}),
        ("small max_bytes", ai, "types", {"max_bytes": 1024}),
        ("consent preview", ai, "fix_ids", {}),
        ("commit as ai", ai, "commit", {}),
        ("commit init as ai", ai, "commit", {"init": True}),
        ("commit as owner", owner, "commit", {"reason": "reference"}),
        (
            "edit missing note",
            ai,
            "append",
            {"ref": "No such note", "heading": "Notes", "text": "x"},
        ),
        ("link missing target", ai, "link", {"ref": IDEA, "name": "part_of", "target_ref": "Nope"}),
        (
            "owner edit missing note",
            owner,
            "append",
            {"ref": "No such note", "heading": "N", "text": "x"},
        ),
        ("handler not found", ai, "review show", {"proposal_id": "p_missing"}),
        ("not started success", fresh, "types", {}),
        ("not started handler error", fresh, "read", {"ref": "No such note"}),
        ("not started bad arguments", fresh, "read", {}),
        ("not started consent preview", fresh, "fix_ids", {}),
        ("not started doctor", fresh, "doctor", {}),
        ("not started unknown", fresh, "no such command", {}),
        ("garden write without plan", garden, "write", {"content": record}),
        ("garden rename", garden, "rename", {"ref": IDEA, "new_title": "Other"}),
        (
            "garden capture over budget",
            {**garden, "garden_remaining": 1},
            "capture",
            {"records": [record, record]},
        ),
        (
            "garden write with budget",
            {**garden, "garden_remaining": 2},
            "write",
            {"content": record},
        ),
        ("garden read", garden, "types", {}),
    ]


def capture_dispatch(vault: Path, real_gate: Callable[..., Any]) -> dict[str, Any]:
    from brain.onboarding import gate
    from brain.onboarding.setup import local

    session_cls, dispatch = _api()
    saved_binding = local.bound_vault
    local.bound_vault = lambda: vault.resolve()  # type: ignore[assignment]
    cases = []
    for label, options, name, arguments in _dispatch_cases(vault):
        opts = dict(options)
        remaining = opts.pop("garden_remaining", None)
        session = session_cls(vault, opts.pop("actor"), **opts)
        if remaining is not None:
            session.garden_remaining = remaining
        result = dispatch(session, name, dict(arguments))
        cases.append(
            {
                "label": label,
                "command": name,
                "arguments": arguments,
                "result": result,
                "session": _session_view(session),
            }
        )
    patched = gate.check
    gate.check = real_gate
    try:
        for name in ("types", "doctor", "onboarding", "session_start"):
            result = dispatch(session_cls(vault, "ai:test"), name, {})
            cases.append({"label": f"gate {name}", "command": name, "result": result})
    finally:
        gate.check = patched
        local.bound_vault = saved_binding  # type: ignore[assignment]
    return {"cases": cases}


def _parse_cases(record_file: Path) -> list[list[str]]:
    return [
        ["find", "garden", "--types", "project", "idea"],
        ["find", "garden", "--types", "project", "--limit", "3"],
        ["template", "idea", "--json"],
        ["check", "--fix", "ids"],
        ["write", f"@{record_file}"],
        ["write", '{"type": "idea", "title": "Inline"}'],
        ["update_field", "Garden", "status", '"active"'],
        ["read", "Garden", "--depth", "bogus"],
        ["read", "Garden", "--depth", "outline"],
        ["reset"],
        ["reset", "content", "--dry-run"],
        ["--max-bytes", "2000", "types"],
        ["types", "--max-bytes", "2000", "--json"],
        ["--client", "opencode", "--acting-role", "gardener", "find", "x"],
        ["unlock", "read", "Garden", "--confidential"],
        ["review", "list"],
        ["review", "confirm", "p_1", "--help"],
        ["dashboard", "open", "--no-browser"],
        ["backup", "list"],
        ["mcp", "--transport", "http", "--port", "9000"],
        ["setup", "/tmp/somewhere", "--rebind"],
        ["capture", '[{"type": "idea", "title": "A"}]'],
        ["vault"],
        ["nonsense"],
        ["--version"],
        [],
        ["permissions", "presets"],
        ["permissions", "preset", "balanced", "--reason", "Chosen in chat"],
        ["permissions", "rules"],
    ]


def _run(fn: Callable[[], Any]) -> dict[str, Any]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            value: Any = fn()
            error = None
        except SystemExit as exc:
            value, error = None, f"SystemExit({exc.code})"
        except Exception as exc:  # the reference records any failure
            value, error = None, f"{type(exc).__name__}: {exc}"
    return {"value": value, "error": error, "output": out.getvalue()}


def _main_cases(record_file: Path) -> list[list[str]]:
    return [
        ["doctor"],
        ["onboarding"],
        ["types", "--json"],
        ["--json", "template", "idea"],
        ["template", "idea", "--json"],
        ["check", "--fix", "ids", "--json"],
        ["write", f"@{record_file}", "--json"],
        ["--json", "reset", "--dry-run"],
        ["reset", "cache", "--dry-run"],
        ["reset", "content"],
        ["--json", "delete", IDEA, "--dry-run"],
        ["forget", "record", IDEA, "--dry-run"],
        ["--json", "archive", IDEA],
        ["--json", "vault", "delete", "--dry-run"],
        ["--json", "disconnect"],
        ["--json", "build_zip", "/nonexistent/out.zip", "--repository", "/nonexistent"],
        ["--json", "atlas", "/nonexistent/dir/atlas.html"],
        ["--client", "opencode", "unlock", "x", "--confidential"],
        ["--acting-role", "gardener", "find", "x"],
        ["--vault", "/elsewhere", "types"],
        ["--client", "bad name!", "types"],
        ["--client", "opencode", "setup"],
        ["--client", "opencode", "--acting-role", "gardener", "types", "--json"],
        ["setup"],
        ["manage"],
        ["mcp"],
        ["unlock", "x", "--confidential"],
        ["--json", "check", "--fix", "other"],
        ["--client", "opencode", "--json", "consent preview"],
        ["nonsense"],
        ["read", "Garden", "--depth", "bogus"],
        ["--json", "permissions", "presets"],
    ]


# Rich subtracts a column from COLUMNS on legacy Windows consoles. Render the
# fixture with the same explicit width and box drawing on every host.
@patch("rich.console.detect_legacy_windows", new=lambda: False)
@patch("typer.rich_utils.MAX_WIDTH", new=80)
@patch("typer.rich_utils.FORCE_TERMINAL", new=False)
@patch.dict(os.environ, {"COLUMNS": "80", "LINES": "24", "NO_COLOR": "1"})
def capture_cli(vault: Path) -> dict[str, Any]:
    from capture_setup import isolated_guides

    from brain.entrypoints.cli import main as cli
    from brain.entrypoints.cli import parser as cli_parser
    from brain.onboarding.setup import local
    from brain.secrets import terminal

    record_file = vault.parent / "record.json"
    record_file.write_text('{"type": "idea", "title": "From a file", "statement": "x"}\n')
    parsed = []
    for argv in _parse_cases(record_file):
        result = _run(lambda argv=argv: vars(cli_parser.Parser().parse_args(argv)))
        # Only the parsed setup fixture is a native Path. Preserve its actual
        # components and leave argv, user prose and other command output intact.
        values = result["value"]
        if argv[:1] == ["setup"] and isinstance(values, dict):
            path = values.get("path")
            if isinstance(path, Path):
                values["path"] = path.as_posix()
        parsed.append({"argv": argv, **result})
    saved = (terminal.interactive, local.bound_vault)
    terminal.interactive = lambda: False  # type: ignore[assignment]
    local.bound_vault = lambda: vault.resolve()  # type: ignore[assignment]
    try:

        def run_case(argv: list[str]) -> Any:
            if argv == ["--json", "disconnect"]:
                with isolated_guides(vault.parent):
                    return cli.main(argv)
            return cli.main(argv)

        ran = [
            {"argv": argv, **_run(lambda argv=argv: run_case(argv))}
            for argv in _main_cases(record_file)
        ]
    finally:
        terminal.interactive, local.bound_vault = saved
    return {"parse": parsed, "main": ran}


def capture_registry(vault: Path) -> dict[str, Any]:
    """Every command's flags and signature, in registry order, and the permissions matrix."""
    import dataclasses
    import inspect

    import brain.interfaces.declarations  # noqa: F401 - registers the local commands
    from brain.app import registry

    session_cls, dispatch = _api()
    rows = []
    for cmd in registry.load().values():
        fields = {
            f.name: getattr(cmd, f.name)
            for f in dataclasses.fields(cmd)
            if f.name not in {"handler", "consent"}
        }
        fields["consent"] = cmd.consent.__name__ if cmd.consent else None
        # Preserve which shipped path is the default, independent of checkout and OS.
        signature = str(inspect.signature(cmd.handler))
        checkout = Path(__file__).resolve().parents[1]
        for default in (checkout, checkout / "template"):
            suffix = "" if default == checkout else "/template"
            signature = signature.replace(repr(default), f"Path('<repo>{suffix}')")
        fields["signature"] = signature
        rows.append(fields)
    matrix = dispatch(session_cls(vault, "owner"), "permissions matrix", {"max_bytes": 256000})
    return {"commands": rows, "permissions_matrix": matrix}
