"""Every registered command, called by an AI and by the owner with plausible arguments, answers
with a clean envelope: success, or a failure with a code, a message and a fix. An exception
escaping the command bus is a crash, and fails the test.

This is the broad safety net, not a behaviour test: it proves that nothing crashes on ordinary
input. Commands with deeper tests are listed in ``docs/testing.md``.
"""

import inspect
import json
import shutil
import types
import typing
from pathlib import Path
from typing import Any, Literal

import pytest

from brain.app import registry
from brain.app.bus import dispatch
from brain.app.schema import parameters
from brain.app.session import Session
from brain.index.store.sync import refresh
from brain.kernel.types.resolve import load_registry
from brain.onboarding import gate, vault

COMMANDS = sorted(registry.load())
SEED = "Seed note"
BY_NAME: dict[str, Any] = {
    "ref": SEED,
    "refs": [SEED],
    "title": SEED,
    "new_title": "Renamed",
    "query": "seed",
    "question": "What is the seed note?",
    "request": "remember to buy milk",
    "purpose": "testing",
    "content": {"type": "note", "title": "Smoke"},
    "text": "Hello.",
    "heading": "Notes",
    "date": "2026-12-01",
    "on": "2026-12-01",
    "start": "2026-11-01",
    "end": "2026-12-01",
    "as_of": "2026-12-01",
    "proposal_id": "p_01ARZ3NDEKTSV4RRFFQ69G5FAV",
    "change_id": "c_01ARZ3NDEKTSV4RRFFQ69G5FAV",
    "operation_id": "o_missing",
    "export_id": "x_missing",
    "action_id": "a_missing",
    "expected_digest": "0" * 64,
    "digest": "0" * 64,
    "confirmation": "no, not now",
    "folder": "06 Notes",
    "paths": ["06 Notes/Seed note.md"],
    "path": "06 Notes/Seed note.md",
    "seconds": 0,
    "limit": 5,
    "days": 7,
    "client": "opencode",
    "feature": "mirror",
    "names": ["capture"],
    "reason": "Testing every command.",
    "method": "Check things",
    "name": "x",
    "value": "x",
}


def _value(param: inspect.Parameter) -> Any:
    if param.name in BY_NAME:
        return BY_NAME[param.name]
    annotation = param.annotation
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        annotation = next(a for a in typing.get_args(annotation) if a is not type(None))
    origin = typing.get_origin(annotation)
    if origin is Literal:
        return typing.get_args(annotation)[0]
    if origin is list:
        return []
    if origin is dict or annotation is dict:
        return {}
    return {bool: False, int: 1, float: 0.5}.get(annotation, "x")


def _arguments(name: str) -> dict[str, Any]:
    return {
        p.name: _value(p)
        for p in parameters(registry.load()[name])
        if p.default is inspect.Parameter.empty
    }


@pytest.fixture(scope="module")
def prepared(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("prepared") / "vault"
    # Without its own skill copies (most of the template's files) the vault uses the shipped
    # skills, as a vault does before its first skill install; copying it stays quick.
    shutil.copytree(
        vault.TEMPLATE_ROOT,
        root,
        ignore=lambda folder, _: ["skills"] if folder.endswith("_brain") else [],
    )
    (root / "06 Notes").mkdir(exist_ok=True)
    for title, link in ((SEED, "Other note"), ("Other note", SEED)):
        text = f"---\ntype: note\ntitle: {title}\n---\n## Notes\nAbout seeds. [[{link}]]\n"
        (root / "06 Notes" / f"{title}.md").write_text(text, encoding="utf-8")
    refresh(root, load_registry(root))
    return root


GROUP = 8  # commands per vault copy: copying is the slow part, not the commands
GROUPS = [COMMANDS[i : i + GROUP] for i in range(0, len(COMMANDS), GROUP)]


def _problem(session: Session, name: str) -> str | None:
    try:
        result = dispatch(session, name, _arguments(name))
        json.dumps(result)  # every answer can be sent to a client
    except Exception as exc:
        return f"{name}: crashed with {type(exc).__name__}: {exc}"
    if not isinstance(result["ok"], bool):
        return f"{name}: no ok flag"
    bad = [e for e in result["errors"] if not (e["code"] and e["message"] and e["fix"] is not None)]
    return f"{name}: incomplete error {bad}" if bad else None


@pytest.mark.parametrize("actor", ["ai:smoke", "owner"])
@pytest.mark.parametrize("names", GROUPS, ids=[f"{g[0]}..{g[-1]}" for g in GROUPS])
def test_commands_answer_cleanly(prepared, tmp_path, monkeypatch, names, actor: str) -> None:
    root = tmp_path / "vault"
    shutil.copytree(prepared, root)
    monkeypatch.setattr(gate, "check", lambda *_, **__: None)
    monkeypatch.setattr(gate, "status", lambda *_, **__: {"ready": True, "stage": "ready"})
    session = Session(root, actor, persistent=True)
    dispatch(session, "session_start", {})
    problems = [p for name in names if (p := _problem(session, name))]
    assert not problems, "\n".join(problems)
