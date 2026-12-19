"""Fixtures and helpers for permission and task tests over a disposable vault.

The ``session`` fixture is loaded for every test by ``conftest.py`` (``pytest_plugins``).
"""

import shutil

import pytest

from brain.app.bus import dispatch
from brain.app.session import Session
from brain.onboarding import gate, vault


@pytest.fixture
def session(tmp_path, monkeypatch):
    root = tmp_path / "vault"
    shutil.copytree(vault.TEMPLATE_ROOT, root)
    monkeypatch.setattr(gate, "check", lambda *_, **__: None)
    monkeypatch.setattr(gate, "status", lambda *_, **__: {"ready": True, "stage": "ready"})
    return Session(root, "ai:tasks", persistent=True)


def call(session, name, **arguments):
    result = dispatch(session, name, arguments)
    assert result["ok"], result
    return result["data"]


def planned(session, actions=None, method="Organize supplied facts"):
    return call(
        session,
        "operations plan",
        title="Study task",
        method=method,
        actions=actions
        or [
            {
                "id": "create",
                "command": "write",
                "arguments": {"content": {"type": "note", "title": "Study topic"}},
            },
            {
                "id": "describe",
                "command": "update_section",
                "depends_on": ["create"],
                "arguments": {
                    "ref": "Study topic",
                    "heading": "Notes",
                    "text": "Supplied detail",
                    "create": True,
                },
            },
        ],
    )


def execute(session, plan, selected=None):
    args = {"operation_id": plan["id"], "expected_digest": plan["manifest_digest"]}
    if selected is not None:
        args["selected"] = selected
    return call(session, "operations run", **args)
