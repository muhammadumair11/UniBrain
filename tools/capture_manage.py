"""Capture today's management behaviour before it moves to the AI client (plan/19).

Writes ``manage.json`` into the output folder (default ``reference/``):

* ``plans``: the AI path for every reset scope (``maintenance plan``) and for deleting and
  forgetting a record (``maintenance record``), plus one plan decided in chat and applied.
* ``backups``: the owner path for creating, listing, restoring and deleting an encrypted
  backup, with scripted owner answers.
* ``recover``: an interrupted reset, the gate's recovery stage and the owner's recovery.

Rebinding, repairs and the missing-vault menu are already in ``setup.json``. Everything runs in
temporary folders with the installation settings and machine effects replaced (the sandbox from
``capture_setup.py``). Run ``uv run python tools/capture_manage.py [--out FOLDER]``.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from capture_onboarding import _stable  # noqa: E402
from capture_setup import PASSWORD, Script, _outcome, _sandbox, isolated_guides  # noqa: E402

BACKUP_PASSWORD = "reference-backup-password"


def _vault(base: Path) -> Path:
    from brain.onboarding import choices, vault
    from brain.onboarding.setup import binding
    from brain.onboarding.setup.env import Env

    root = base / "vault"
    vault.create(root, vault.TEMPLATE_ROOT, "Reference Owner", PASSWORD)
    binding.bind(Env.current(), root)
    choices.save_decision(root, "opened", "confirmed")
    (root / "06 Notes").mkdir(exist_ok=True)
    (root / "06 Notes/Keep me.md").write_text("---\ntype: note\ntitle: Keep me\n---\nA note.\n")
    return root


def _files(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def capture_plans(temp: Path) -> dict[str, Any]:
    from brain.app.bus import dispatch
    from brain.app.session import Session
    from brain.onboarding.management import SCOPES

    with _sandbox(temp / "plans"), isolated_guides(temp):
        root = _vault(temp / "plans")
        ai = Session(root, "ai:test")
        data: dict[str, Any] = {
            scope: _outcome(lambda s=scope: dispatch(ai, "maintenance plan", {"scope": s}))
            for scope in SCOPES
        }
        for forget in (False, True):
            arguments = {"ref": "Keep me", "forget": forget}
            label = "record forget" if forget else "record delete"
            data[label] = _outcome(lambda a=arguments: dispatch(ai, "maintenance record", a))
        packet = dispatch(ai, "maintenance plan", {"scope": "cache"})["data"]
        decided = dispatch(
            ai,
            "action decide",
            {
                "action_id": packet["id"],
                "expected_digest": packet["digest"],
                "choice": "approve",
                "confirmation": "yes, clear the cache",
            },
        )
        data["cache decided in chat"] = {"answer": decided, "files": len(_files(root))}
        return data


def _owner(name: str, args: dict[str, Any], answers: list[str]) -> dict[str, Any]:
    from brain.entrypoints.cli.owner_actions import run
    from brain.interfaces.interaction import Owner

    script = Script(answers)
    outcome = _outcome(lambda: run(name, args, ui=Owner(script)))
    return {"outcome": outcome, "log": script.log, "unanswered": script.answers}


def capture_backups(temp: Path) -> dict[str, Any]:
    from brain.secrets import terminal

    saved = terminal.interactive
    terminal.interactive = lambda: True  # the owner is at the terminal
    try:
        with _sandbox(temp / "backups"):
            root = _vault(temp / "backups")
            archive = temp / "backups/out/vault.brainbackup"
            restored = temp / "backups/restored"
            secret = [BACKUP_PASSWORD, BACKUP_PASSWORD]
            data = {
                "create": _owner("backup create", {"destination": archive}, secret),
                "create again": _owner("backup create", {"destination": archive}, secret),
                "list": _owner("backup list", {}, []),
                "restore": _owner(
                    "backup restore",
                    {"archive": archive, "destination": restored},
                    [BACKUP_PASSWORD],
                ),
                "restore wrong password": _owner(
                    "backup restore",
                    {"archive": archive, "destination": temp / "backups/restored-2"},
                    ["wrong"],
                ),
                "delete wrong name": _owner("backup delete", {"archive": archive}, ["nope"]),
                "delete": _owner("backup delete", {"archive": archive}, [archive.name]),
            }
            data["restored files match"] = _files(restored) == _files(root)
            return data
    finally:
        terminal.interactive = saved


def capture_recover(temp: Path) -> dict[str, Any]:
    from brain.onboarding import gate, management
    from brain.secrets import terminal

    saved, terminal.interactive = terminal.interactive, (lambda: True)
    try:
        with _sandbox(temp / "recover"):
            root = _vault(temp / "recover")
            before = _files(root)
            selected = management.plan("content")
            original = management.fileio.replace
            count = 0

            def interrupt(where: Path, relative: str, text: str) -> None:
                nonlocal count
                if relative.endswith(".pending.json"):
                    count += 1
                    if count == 2:
                        raise KeyboardInterrupt("simulated interruption")
                original(where, relative, text)

            management.fileio.replace = interrupt  # type: ignore[assignment]
            try:
                interrupted = _outcome(lambda: management.execute(selected))
            except KeyboardInterrupt:
                interrupted = {"raised": "KeyboardInterrupt"}
            finally:
                management.fileio.replace = original  # type: ignore[assignment]
            stage = gate.status(root, index=None)
            recovered = _outcome(lambda: management.recover())
            return {
                "interrupted": interrupted,
                "stage": {k: stage.get(k) for k in ("stage", "next_action")},
                "recover": recovered,
                "again": _outcome(lambda: management.recover()),
                "files restored": _files(root) == before,
            }
    finally:
        terminal.interactive = saved


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "reference")
    out = parser.parse_args().out
    with tempfile.TemporaryDirectory(prefix="unibrain-reference-") as name:
        temp = Path(name).resolve()
        data = {
            "plans": capture_plans(temp),
            "backups": capture_backups(temp),
            "recover": capture_recover(temp),
        }
        data = _stable(data, temp)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "manage.json"
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
