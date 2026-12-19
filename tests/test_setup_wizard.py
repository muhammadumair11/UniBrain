"""The owner's setup wizard: opening, adopting and creating a vault, and finding Obsidian
(also on Windows, simulated on any machine). All state and vaults are temporary."""

import json
import os
import threading
import webbrowser
from types import SimpleNamespace

import pytest
from support.setup_fixtures import REAL_OPEN_URL, fake_windows

from brain.entrypoints.cli import main as cli
from brain.onboarding import gate, vault
from brain.onboarding.setup import binding, discovery, guides
from brain.onboarding.setup import env as setup_env
from brain.onboarding.setup import local as installation
from brain.onboarding.setup.discovery import obsidian_app as detect_obsidian
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.platforms import windows
from brain.secrets import terminal


def test_setup_hands_off_without_confirmation(local, monkeypatch, capsys):
    root = local / "resume-vault"
    vault.create(root, vault.TEMPLATE_ROOT, "Example Owner", "test-password")
    binding.bind(Env.current(), root)
    owner = (root / "_brain/owner.json").read_bytes()
    monkeypatch.setattr(guides, "provision", lambda *_: None)
    monkeypatch.setattr(terminal, "interactive", lambda: True)
    monkeypatch.setattr(
        terminal, "prompt", lambda *a, **kw: pytest.fail("Must not ask for another password")
    )
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("Must not ask for confirmation"))
    opened_urls = []
    monkeypatch.setattr(setup_env, "open_url", lambda url: opened_urls.append(url))
    assert cli.main(["setup"]) == 0
    assert gate.status(root, index=None)["stage"] == "onboarding"
    # A complete vault asks nothing, so the courtesy launch stays at creation time.
    assert not opened_urls
    assert (root / "_brain/owner.json").read_bytes() == owner
    output = capsys.readouterr().out
    assert "Copy and send this prompt:" in output
    assert "`uv run unibrain onboarding`" in output
    assert "one question at a time" in output
    assert '"ok":' not in output
    assert cli.main(["setup"]) == 0
    assert "Copy and send this prompt:" in capsys.readouterr().out


@pytest.mark.parametrize("launch_fails", [False, True])
def test_windows_setup_continues_without_browser_controller(local, monkeypatch, launch_fails):
    root = local / "windows-launch-vault"
    monkeypatch.setattr(guides, "provision", lambda *_: None)
    monkeypatch.setattr(terminal, "interactive", lambda: True)
    monkeypatch.setattr(terminal, "prompt", lambda *a, **kw: "test-password")
    fake_windows(monkeypatch)
    monkeypatch.setattr(
        webbrowser, "open", lambda url: pytest.fail("Must not use a waiting browser controller")
    )
    events = []
    launched = threading.Event()
    finished = threading.Event()

    def launch(url):
        events.append("launch")
        assert url.startswith("obsidian://open?")
        launched.set()
        finished.set()
        if launch_fails:
            raise OSError("URI association unavailable")

    monkeypatch.setattr(os, "startfile", launch, raising=False)
    monkeypatch.setattr(setup_env, "open_url", REAL_OPEN_URL)
    answers = iter(["Example Owner", "yes"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert cli.main(["setup", str(root)]) == 0
    assert finished.wait(timeout=2)
    assert events == ["launch"]
    assert gate.status(root, index=None)["stage"] == "onboarding"


def test_setup_handoff_does_not_wait_for_stalled_obsidian_launch(local, monkeypatch):
    root = local / "stalled-launch-vault"
    monkeypatch.setattr(guides, "provision", lambda *_: None)
    monkeypatch.setattr(terminal, "interactive", lambda: True)
    monkeypatch.setattr(terminal, "prompt", lambda *a, **kw: "test-password")
    fake_windows(monkeypatch)
    launched = threading.Event()
    release = threading.Event()
    finished = threading.Event()

    def stalled_launch(url):
        launched.set()
        try:
            assert release.wait(timeout=15)
        finally:
            finished.set()

    monkeypatch.setattr(os, "startfile", stalled_launch, raising=False)
    monkeypatch.setattr(setup_env, "open_url", REAL_OPEN_URL)
    answers = iter(["Example Owner", "yes"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    try:
        assert cli.main(["setup", str(root)]) == 0
        assert not finished.is_set()
        assert gate.status(root, index=None)["stage"] == "onboarding"
    finally:
        release.set()
        assert finished.wait(timeout=2)


def test_setup_adopts_existing_obsidian_vault_without_changing_files(local, monkeypatch):
    root = local / "obsidian-vault"
    (root / ".obsidian").mkdir(parents=True)
    original = {
        "Welcome.md": b"# My existing note\r\nKeep this exactly.\r\n",
        ".obsidian/core-plugins.json": b'["file-explorer", "graph"]\n',
        ".obsidian/workspace.json": b'{"existing": true}\n',
    }
    for name, content in original.items():
        (root / name).write_bytes(content)
    monkeypatch.setattr(guides, "provision", lambda *_: None)
    monkeypatch.setattr(terminal, "interactive", lambda: True)
    monkeypatch.setattr(terminal, "prompt", lambda *args, **kwargs: "test-password")
    monkeypatch.setattr(setup_env, "open_url", lambda url: True)
    answers = iter([str(root), "Example Owner", "yes"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert cli.main(["setup"]) == 0
    assert installation.bound_vault() == root
    assert gate.status(root, index=None)["stage"] == "onboarding"
    assert (root / vault.MANIFEST).is_file()
    for name, content in original.items():
        assert (root / name).read_bytes() == content
    assert cli.main(["setup"]) == 0  # Rerunning setup resumes, rather than reinitializing.
    from brain.secrets.store import authenticate

    assert authenticate(root, "test-password")


@pytest.mark.parametrize("conflict", ["Home.md", "_brain", "09 Tasks"])
def test_adoption_conflicts_preserve_existing_files(local, conflict):
    root = local / "conflicting-vault"
    (root / ".obsidian").mkdir(parents=True)
    (root / conflict).write_bytes(b"existing content")
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    with pytest.raises(ValueError):
        vault.adopt(root, vault.TEMPLATE_ROOT, "Example Owner", "test-password")
    after = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert after == before
    assert not (root / vault.MANIFEST).exists()


def test_adoption_write_failure_rolls_back_added_files(local, monkeypatch):
    root = local / "write-failure-vault"
    (root / ".obsidian").mkdir(parents=True)
    (root / "Welcome.md").write_bytes(b"keep me")
    before = set(root.rglob("*"))
    path_type = type(root)
    original_open = path_type.open

    def fail_owner_file(path, *args, **kwargs):
        if path == root / "_brain/owner.json" and args == ("xb",):
            raise OSError("simulated disk failure")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(path_type, "open", fail_owner_file)
    with pytest.raises(OSError, match="simulated disk failure"):
        vault.adopt(root, vault.TEMPLATE_ROOT, "Example Owner", "test-password")
    assert set(root.rglob("*")) == before
    assert (root / "Welcome.md").read_bytes() == b"keep me"


def test_setup_wizard_creates_binds_and_starts_onboarding(local, monkeypatch):
    monkeypatch.setattr(guides, "provision", lambda *_: None)
    monkeypatch.setattr(terminal, "interactive", lambda: True)
    monkeypatch.setattr(terminal, "prompt", lambda *args, **kwargs: "test-password")
    monkeypatch.setattr(setup_env, "open_url", lambda url: True)
    answers = iter(["Example Owner", "yes"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    root = local / "wizard-vault"
    assert cli.main(["setup", str(root)]) == 0
    assert installation.bound_vault() == root
    assert gate.status(root, index=None)["stage"] == "onboarding"
    assert (root / ".agents/skills").is_dir()
    assert cli.main(["setup"]) == 0


def test_app_detection_requires_executable_and_preserves_portable_setting(local, monkeypatch):
    fake_windows(monkeypatch)
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("PROGRAMFILES", str(local / "programs"))
    monkeypatch.setenv("PROGRAMFILES(X86)", str(local / "programs-x86"))
    monkeypatch.setattr(setup_env, "_processes", lambda: [])
    assert detect_obsidian(Env.current()) is None
    executable = local / "Programs/Obsidian/Obsidian.exe"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"test placeholder; never executed")
    assert detect_obsidian(Env.current()) == str(executable)
    executable.unlink()
    portable = local / "Portable/Obsidian.exe"
    portable.parent.mkdir()
    portable.write_bytes(b"test placeholder; never executed")
    discovery.remember_obsidian(Env.current(), portable)
    assert detect_obsidian(Env.current()) == str(portable)
    root = local / "portable-vault"
    vault.create(root, vault.TEMPLATE_ROOT, "Example", "test-password")
    binding.bind(Env.current(), root)
    assert installation.load()["obsidian"] == str(portable)
    portable.unlink()
    assert detect_obsidian(Env.current()) is None


def test_windows_setup_discovers_and_remembers_nonstandard_app(local, monkeypatch):
    monkeypatch.setattr(discovery, "obsidian_app", lambda *_: None)
    fake_windows(monkeypatch)
    executable = local / "Custom location/Obsidian.exe"
    executable.parent.mkdir()
    executable.write_bytes(b"test placeholder; never executed")
    installer = local / "Obsidian-Setup.exe"
    installer.write_bytes(b"installer is not an installed application")
    calls = []

    def discover(*args, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps(
                [str(installer), str(local / "missing/Obsidian.exe"), str(executable)]
            ),
        )

    monkeypatch.setattr(windows.subprocess, "run", discover)
    assert discovery.discover_obsidian(Env.current()) == str(executable.resolve())
    assert installation.load()["obsidian"] == str(executable.resolve())
    assert calls[0]["timeout"] == 15
    assert detect_obsidian(Env.current()) == str(executable)


@pytest.mark.parametrize("output", ["invalid json", "null", '"wrong shape"', "[]"])
def test_windows_discovery_failure_keeps_setup_locked(local, monkeypatch, output):
    monkeypatch.setattr(discovery, "obsidian_app", lambda *_: None)
    monkeypatch.setattr(installation.sys, "platform", "win32")
    monkeypatch.setattr(
        windows.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=output),
    )
    assert discovery.discover_obsidian(Env.current()) is None
    assert not installation.load()
    assert gate.status(index=None)["stage"] == "obsidian"


def test_windows_discovery_timeout_is_recoverable(local, monkeypatch):
    monkeypatch.setattr(discovery, "obsidian_app", lambda *_: None)
    monkeypatch.setattr(installation.sys, "platform", "win32")

    def timeout(*args, **kwargs):
        raise windows.subprocess.TimeoutExpired("powershell.exe", 15)

    monkeypatch.setattr(windows.subprocess, "run", timeout)
    assert discovery.discover_obsidian(Env.current()) is None


def test_setup_prompts_for_undiscovered_app_and_remembers_it(local, monkeypatch):
    monkeypatch.setattr(guides, "provision", lambda *_: None)
    monkeypatch.setattr(discovery, "discover_obsidian", lambda *_: None)
    monkeypatch.setattr(terminal, "interactive", lambda: True)
    monkeypatch.setattr(terminal, "prompt", lambda *args, **kwargs: "test-password")
    monkeypatch.setattr(setup_env, "open_url", lambda url: True)
    executable = local / "Portable/Obsidian.exe"
    executable.parent.mkdir()
    executable.write_bytes(b"test placeholder; never executed")
    answers = iter([f'"{executable}"', "Example Owner", "yes"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    root = local / "new-vault"
    assert cli.main(["setup", str(root)]) == 0
    assert installation.load()["obsidian"] == str(executable.resolve())
    assert installation.bound_vault() == root
    assert gate.status(root, index=None)["stage"] == "onboarding"
