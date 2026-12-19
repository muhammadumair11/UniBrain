"""Capture today's setup behaviour as reference data before the P6 rebuild.

Writes ``setup.json`` into the output folder (default ``reference/``):

* ``trees``: every file a new vault gets from ``vault.create``, and what ``vault.adopt`` adds
  to an existing Obsidian vault while keeping its notes and settings.
* ``gate``: ``gate.status`` and ``gate.check`` at each setup stage (no Obsidian, no vault,
  vault not opened, onboarding, recovery, wrong vault, missing vault).
* ``flows``: the interactive ``setup`` flow driven by scripted owner answers: new vault,
  adopted vault, missing Obsidian, rerun after setup, and a vault inside the source checkout.
* ``branches``: moving to another vault, repairing damaged settings or onboarding decisions,
  every choice of the missing-vault menu, re-initialising after a full reset.
* ``create``: the ``create`` command (client configuration excluded).

Everything runs in a temporary folder with the installation settings, Obsidian detection,
discovery files and the Obsidian launch replaced, so it never touches this machine's
installation, the owner's vault or this checkout. Run with
``uv run python tools/capture_setup.py [--out FOLDER]``; compare with ``compare_reference.py``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "reference-only-password"
TEXT = (".md", ".yaml", ".yml", ".json", ".base", ".canvas", ".css", ".txt", ".toml")
# Files whose bytes are random on every run (key material); only their presence is compared.
RANDOM = ("_brain/secrets/", "_brain/keys/")


@contextmanager
def isolated_guides(temp: Path) -> Iterator[None]:
    """Exercise disconnect against both owner-prefixed and fully managed guides."""
    from brain.onboarding.setup import clients, guides, local

    checkout = temp / "reference-checkout"
    checkout.mkdir(parents=True, exist_ok=True)
    for name in guides.GUIDES:
        prefix = "" if name == "GEMINI.md" else "Owner text.\n"
        (checkout / name).write_text(
            prefix + guides.MARKER + "\nManaged guide.\n", encoding="utf-8"
        )
    previous = local.installation_root, clients.detected
    local.installation_root = lambda: checkout
    clients.detected = lambda *_: {}
    try:
        yield
    finally:
        local.installation_root, clients.detected = previous


def _tree(root: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        relative = path.relative_to(root).as_posix()
        data = path.read_bytes()
        if path.name == ".unibrain-skill":
            data = data.replace(b"\r\n", b"\n")
        if relative.startswith(RANDOM) or relative == "_brain/secret-store.json":
            files[relative] = "<random>"
        elif relative.endswith(TEXT):
            try:
                files[relative] = data.decode("utf-8").replace("\r\n", "\n")
            except UnicodeDecodeError:
                files[relative] = "<binary " + hashlib.sha256(data).hexdigest() + ">"
        else:
            files[relative] = "<binary " + hashlib.sha256(data).hexdigest() + ">"
    return files


class Script:
    """Scripted owner answers; records every prompt and message in order."""

    def __init__(self, answers: list[str]) -> None:
        self.answers = list(answers)
        self.log: list[str] = []

    def ask(self, label: str, *, secret: bool = False) -> str:
        self.log.append(("secret? " if secret else "ask? ") + label)
        if not self.answers:
            raise EOFError(label)
        return self.answers.pop(0)

    def tell(self, text: str) -> None:
        self.log.append("tell: " + text)


@contextmanager
def _sandbox(temp: Path, *, obsidian: bool = True) -> Iterator[dict[str, Any]]:
    """Point installation settings at a temporary folder and stub machine-level effects."""
    from brain.onboarding.setup import discovery, guides, local
    from brain.onboarding.setup import env as setup_env
    from brain.onboarding.setup.platforms import windows
    from brain.secrets import window
    from brain.secrets.store import SecretStoreError

    def no_window(*_args: Any, **_kwargs: Any) -> None:
        raise SecretStoreError("Reference captures never open the private window.")

    seen: dict[str, Any] = {"opened": []}
    saved = {
        "config_path": local.config_path,
        "obsidian": discovery.obsidian_app,
        "registered": windows.registered_obsidian,
        "provision_discovery": guides.provision,
        "open": setup_env.open_url,
        "window": window.ask,
    }
    config = temp / "config" / "installation.json"
    local.config_path = lambda: config  # type: ignore[assignment]
    windows.registered_obsidian = lambda: []
    discovery.obsidian_app = (lambda *_: "/stub/Obsidian") if obsidian else (lambda *_: None)
    guides.provision = lambda *_: None
    setup_env.open_url = seen["opened"].append
    window.ask = no_window  # type: ignore[assignment]
    try:
        yield seen
    finally:
        local.config_path = saved["config_path"]  # type: ignore[assignment]
        discovery.obsidian_app = saved["obsidian"]
        windows.registered_obsidian = saved["registered"]
        guides.provision = saved["provision_discovery"]
        setup_env.open_url = saved["open"]
        window.ask = saved["window"]


def _portable_paths(text: str) -> str:
    # Handle nested JSON without consuming its escaped quotes or line endings.
    text = re.sub(
        r'(?:<repo>|<tmp>)(?:(?:/|\\+)[^\\/"\r\n,]+)+',
        lambda match: re.sub(r"\\+", "/", match[0]),
        text,
    )
    # shlex quotes a drive path even when the canonical fixture needs no quotes.
    text = text.replace("uv run --project '<tmp>/checkout'", "uv run --project <tmp>/checkout")
    return text


def _clean(value: Any, temp: Path) -> Any:
    from urllib.parse import quote

    def portable(text: str) -> str:
        for folder, label in (
            (Path(sys.executable), "<python>"),
            (temp / "reference-checkout", "<repo>"),
            (temp, "<tmp>"),
            (ROOT, "<repo>"),
        ):
            for path in (str(folder), folder.as_posix()):
                text = text.replace(quote(path, safe=""), label)
                # Client patches can be JSON inside a second JSON string.
                for depth in (8, 4, 2, 1):
                    text = text.replace(path.replace("\\", "\\" * depth), label)
        if text.startswith("obsidian://open?path=<tmp>"):
            text = text.replace("%5C", "%2F")
        return _portable_paths(text.replace("\r\n", "\n"))

    def walk(item: Any) -> Any:
        if isinstance(item, dict):
            return {portable(key): walk(child) for key, child in item.items()}
        if isinstance(item, list):
            return [walk(child) for child in item]
        return portable(item) if isinstance(item, str) else item

    return walk(json.loads(json.dumps(value, sort_keys=True, default=str)))


def _outcome(run: Callable[[], Any]) -> dict[str, Any]:
    try:
        return {"result": run()}
    except Exception as exc:  # the reference records every outcome
        return {"raised": type(exc).__name__, "message": str(exc)}


def capture_trees(temp: Path) -> dict[str, Any]:
    from brain.onboarding import vault

    created = temp / "created"
    vault.create(created, vault.TEMPLATE_ROOT, "Reference Owner", PASSWORD)
    existing = temp / "existing"
    (existing / ".obsidian").mkdir(parents=True)
    (existing / ".obsidian/app.json").write_text('{"keep": true}\n')
    (existing / "My note.md").write_text("Keep me.\n")
    before = _tree(existing)
    vault.adopt(existing, vault.TEMPLATE_ROOT, "Reference Owner", PASSWORD)
    after = _tree(existing)
    conflict = temp / "conflict"
    (conflict / ".obsidian").mkdir(parents=True)
    (conflict / "Home.md").write_text("mine\n")
    return {
        "create": _tree(created),
        "adopt_added": {k: v for k, v in after.items() if k not in before},
        "adopt_kept": {k: after[k] == v for k, v in before.items()},
        "adopt_conflict": _outcome(
            lambda: vault.adopt(conflict, vault.TEMPLATE_ROOT, "Reference Owner", PASSWORD)
        ),
        "create_not_empty": _outcome(
            lambda: vault.create(existing, vault.TEMPLATE_ROOT, "Reference Owner", PASSWORD)
        ),
    }


def capture_gate(temp: Path) -> dict[str, Any]:
    from brain.onboarding import choices, gate, vault
    from brain.onboarding.setup import binding, local
    from brain.onboarding.setup.env import Env

    rows: dict[str, Any] = {}

    def record(label: str, root: Path | None = None) -> None:
        rows[label] = {
            "status": _outcome(lambda: gate.status(root, index=None)),
            "check find": _outcome(lambda: gate.check(root, "find", index=None)),
        }

    with _sandbox(temp / "gate-none", obsidian=False):
        record("obsidian missing")
    with _sandbox(temp / "gate"):
        record("no vault")
        root = temp / "gate-vault"
        vault.create(root, vault.TEMPLATE_ROOT, "Reference Owner", PASSWORD)
        binding.bind(Env.current(), root)
        record("not opened", root)
        choices.save_decision(root, "opened", "launched")
        record("launched", root)
        choices.save_decision(root, "opened", "confirmed")
        record("onboarding", root)
        record("wrong vault", temp / "elsewhere")
        pending = local.config_path().with_suffix(".pending.json")
        pending.write_text("{}\n")
        record("recovery", root)
        pending.unlink()
        (root / "_brain/manifest.json").unlink()
        record("vault missing", root)
    return rows


def capture_flows(temp: Path) -> dict[str, Any]:
    from brain.interfaces.interaction import Owner
    from brain.interfaces.setup_wizard import run_setup

    def flow(
        name: str,
        answers: list[str],
        *,
        path: Path | None,
        obsidian: bool = True,
        prepare: Callable[[], None] | None = None,
        again: bool = False,
    ) -> dict[str, Any]:
        with _sandbox(temp / f"flow-{name}", obsidian=obsidian) as seen:
            if prepare:
                prepare()
            script = Script(answers)
            args = {"rebind": False, "obsidian": None, "path": path}
            first = _outcome(lambda: run_setup(dict(args), Owner(script)))
            result: dict[str, Any] = {"outcome": first, "log": script.log, "opened": seen["opened"]}
            if again:
                rerun = Script([])
                result["rerun"] = _outcome(lambda: run_setup(dict(args), Owner(rerun)))
                result["rerun_log"] = rerun.log
            return result

    existing = temp / "flow-adopt-vault"

    def make_existing() -> None:
        (existing / ".obsidian").mkdir(parents=True)
        (existing / "Old note.md").write_text("Keep me.\n")

    plain = temp / "flow-plain-folder"

    def make_plain() -> None:
        plain.mkdir()
        (plain / "notes.txt").write_text("not a vault\n")

    secret = [PASSWORD, PASSWORD]
    return {
        "new vault": flow(
            "new", ["Reference Owner", *secret], path=temp / "flow-new-vault", again=True
        ),
        "adopt vault": flow(
            "adopt", ["Reference Owner", *secret], path=existing, prepare=make_existing
        ),
        "ask for path": flow(
            "ask", [str(temp / "flow-asked-vault"), "Reference Owner", *secret], path=None
        ),
        "obsidian missing": flow("missing", [""], path=None, obsidian=False),
        "inside checkout": flow("inside", [], path=ROOT / "vault-inside-checkout"),
        "folder not a vault": flow("plain", [], path=plain, prepare=make_plain),
    }


def _run(
    temp: Path,
    name: str,
    answers: list[str],
    *,
    path: Path | None = None,
    rebind: bool = False,
    prepare: Callable[[Path], None] | None = None,
) -> dict[str, Any]:
    """Run the interactive setup in its own sandbox, then report the binding and settings files."""
    from brain.interfaces.interaction import Owner
    from brain.interfaces.setup_wizard import run_setup
    from brain.onboarding.setup import local

    base = temp / f"branch-{name}"
    with _sandbox(base) as seen:
        if prepare:
            prepare(base)
        script = Script(answers)
        args = {"rebind": rebind, "obsidian": None, "path": path}
        outcome = _outcome(lambda: run_setup(args, Owner(script)))
        config = local.config_path()
        return {
            "outcome": outcome,
            "log": script.log,
            "unanswered": script.answers,
            "opened": seen["opened"],
            "binding": _outcome(lambda: str(local.bound_vault())),
            "settings_files": sorted(p.name for p in config.parent.glob("*")),
        }


def _bound(base: Path, folder: str = "vault") -> Path:
    """A created, bound and opened vault inside ``base``."""
    from brain.onboarding import choices, vault
    from brain.onboarding.setup import binding
    from brain.onboarding.setup.env import Env

    root = base / folder
    vault.create(root, vault.TEMPLATE_ROOT, "Reference Owner", PASSWORD)
    binding.bind(Env.current(), root)
    choices.save_decision(root, "opened", "confirmed")
    return root


def capture_branches(temp: Path) -> dict[str, Any]:
    """Setup branches beyond first-time setup: moving, repairing, a missing vault, a full reset."""
    import shutil

    from brain.onboarding.setup import local

    secret = ["Reference Owner", PASSWORD, PASSWORD]

    def damage_settings(base: Path) -> None:
        local.config_path().parent.mkdir(parents=True, exist_ok=True)
        local.config_path().write_text("not json\n")

    def damage_decisions(base: Path) -> None:
        root = _bound(base)
        (root / "_brain/onboarding/decisions.json").write_text("[broken\n")

    def lose_vault(base: Path) -> None:
        shutil.rmtree(_bound(base))

    def full_reset(base: Path) -> None:
        root = _bound(base)
        # What a full reset leaves: no owner, no master key, no setup decisions.
        (root / "_brain/secrets/master.json").unlink()
        (root / "_brain/owner.json").unlink()
        (root / "_brain/onboarding/decisions.json").unlink()

    def other(name: str) -> Path:
        return temp / f"branch-{name}" / "other"

    return {
        "move without rebind": _run(temp, "move", [], path=other("move"), prepare=_bound),
        "move with rebind": _run(
            temp, "rebind", ["REBIND", *secret], path=other("rebind"), rebind=True, prepare=_bound
        ),
        "move cancelled": _run(
            temp, "rebind-no", ["no"], path=other("rebind-no"), rebind=True, prepare=_bound
        ),
        "damaged settings": _run(temp, "damaged", [], prepare=damage_settings),
        "damaged settings repaired": _run(
            temp,
            "repair",
            ["REPAIR", *secret],
            path=other("repair"),
            rebind=True,
            prepare=damage_settings,
        ),
        "damaged settings kept": _run(
            temp, "repair-no", ["no"], rebind=True, prepare=damage_settings
        ),
        "damaged decisions repaired": _run(
            temp, "decisions", ["REPAIR ONBOARDING"], rebind=True, prepare=damage_decisions
        ),
        "damaged decisions kept": _run(
            temp, "decisions-no", ["no"], rebind=True, prepare=damage_decisions
        ),
        "missing vault: create here": _run(temp, "lost-1", ["1", *secret], prepare=lose_vault),
        "missing vault: locate": _run(
            temp, "lost-2", ["2", str(other("lost-2")), "REBIND", *secret], prepare=lose_vault
        ),
        "missing vault: restore": _run(temp, "lost-3", ["3"], prepare=lose_vault),
        "missing vault: disconnect": _run(temp, "lost-4", ["4"], prepare=lose_vault),
        "missing vault: cancel": _run(temp, "lost-0", ["0"], prepare=lose_vault),
        "missing vault: invalid": _run(temp, "lost-9", ["9"], prepare=lose_vault),
        "after full reset": _run(temp, "reset", secret, prepare=full_reset),
        "after full reset, no name": _run(temp, "reset-noname", [""], prepare=full_reset),
        "already set up": _run(temp, "done", [], prepare=_bound),
    }


def capture_create(temp: Path) -> dict[str, Any]:
    """The ``create`` command, without client configuration (never run against real clients)."""
    from brain.interfaces.create_wizard import create_vault
    from brain.interfaces.interaction import Owner
    from brain.onboarding import vault
    from brain.onboarding.setup import local

    def run(name: str, answers: list[str], **options: Any) -> dict[str, Any]:
        base = temp / f"create-{name}"
        base.mkdir()
        with _sandbox(base, obsidian=options.pop("obsidian", True)) as seen:
            if options.pop("bound", False):
                _bound(base, "existing")
            script = Script([a.replace("<base>", str(base)) for a in answers])
            args = {"template": vault.TEMPLATE_ROOT, "open": False, "setup_ai": False, **options}
            outcome = _outcome(lambda: create_vault(None, args, Owner(script)))
            return {
                "outcome": outcome,
                "log": script.log,
                "unanswered": script.answers,
                "opened": seen["opened"],
                "binding": _outcome(lambda: str(local.bound_vault())),
                "beside_vault": sorted(p.name for p in base.iterdir()),
            }

    secret = ["Reference Owner", PASSWORD, PASSWORD]
    return {
        "create": run("plain", ["Brain", "<base>", *secret, "n"]),
        "create with recovery note and open": run(
            "open", ["Brain", "<base>", *secret, "y"], open=True
        ),
        "bad name": run("bad", ["a/b"]),
        "no Obsidian": run("missing", ["Brain", "<base>"], obsidian=False),
        "already bound": run("bound", ["Brain", "<base>"], bound=True),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "reference")
    out = parser.parse_args().out
    with tempfile.TemporaryDirectory(prefix="unibrain-reference-") as name:
        temp = Path(name).resolve()
        data = {
            "trees": capture_trees(temp),
            "gate": capture_gate(temp),
            "flows": capture_flows(temp),
            "branches": capture_branches(temp),
            "create": capture_create(temp),
        }
        data = _clean(data, temp)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "setup.json"
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
