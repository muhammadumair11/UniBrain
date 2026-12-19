"""Fixtures for setup and gate tests: a fake installation, a bound vault, a fake Windows.

Loaded for every test by ``conftest.py`` (``pytest_plugins``).
"""

import sys
from types import SimpleNamespace

import pytest

from brain.agency.safeguards import FEATURES
from brain.app.bus import dispatch
from brain.app.session import Session
from brain.index.store import Index
from brain.kernel.io import lock
from brain.onboarding import checklist, vault
from brain.onboarding.setup import binding, discovery
from brain.onboarding.setup import env as setup_env
from brain.onboarding.setup import local as installation
from brain.onboarding.setup.env import Env


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setattr(installation, "config_path", lambda: tmp_path / "local/install.json")
    monkeypatch.setattr(discovery, "obsidian_app", lambda *_: "installed-obsidian")
    monkeypatch.delenv("UNIBRAIN_VAULT", raising=False)
    monkeypatch.delenv("BRAIN_VAULT", raising=False)
    return tmp_path


# The real opener, kept before the test guards replace it: tests that check the Obsidian launch
# stub the operating system's launcher (os.startfile) themselves.
REAL_OPEN_URL = setup_env.open_url


def fake_windows(monkeypatch):
    """Run Windows code paths on any machine: the platform reads as Windows to the code under
    test, while the file lock keeps using this machine's own locking and no real command
    lookup runs (it needs Windows APIs)."""
    real = SimpleNamespace(platform=sys.platform)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(lock, "sys", real)
    monkeypatch.setattr(setup_env.shutil, "which", lambda *_: None)


@pytest.fixture
def initialized(local):
    root = local / "vault"
    vault.create(root, vault.TEMPLATE_ROOT, "Example Owner", "test-only-password")
    binding.bind(Env.current(), root)
    return root


def run(root, command, **arguments):
    result = dispatch(Session(root, "owner"), command, arguments)
    assert result["ok"], result
    return result


def complete(root):
    for record in (
        {
            "type": "profile",
            "title": "Example profile",
            "name": "Example Owner",
            "preferred_name": "Example",
            "timezone": "UTC",
        },
        {"type": "value", "title": "Learning", "statement": "Keep learning"},
        {"type": "aspiration", "title": "Become patient", "statement": "Be patient"},
        {"type": "constitution", "title": "My rules", "red_lines": ["Ask before sending"]},
        {
            "type": "note",
            "title": "AI boundaries",
            "tags": ["ai-boundaries"],
            "body": "Ask before external actions.",
        },
    ):
        run(root, "onboarding_submit", content=record)
    run(root, "dial set", mode="balanced")
    run(root, "onboarding_privacy", profile="strict")
    for feature in FEATURES:
        run(root, "self setup", feature=feature, disable=True)
    progress = checklist.progress(Index(root), Session(root, "owner").registry)
    for item in progress["pending"]:
        run(
            root,
            "onboarding_decide",
            item=item["id"],
            decision="confirmed" if item["required"] else "declined",
        )
