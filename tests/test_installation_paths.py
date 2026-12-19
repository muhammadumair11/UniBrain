"""Installation discovery uses only temporary user profiles and settings."""

import json
from pathlib import Path

import pytest

from brain.onboarding import gate
from brain.onboarding.setup import discovery
from brain.onboarding.setup import local as installation


@pytest.fixture
def paths(tmp_path, monkeypatch):
    home = tmp_path / "home"
    process = tmp_path / "process"
    monkeypatch.setattr(installation.sys, "platform", "win32")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(installation, "installation_root", lambda: tmp_path / "checkout")
    monkeypatch.setenv("LOCALAPPDATA", str(process))
    # sys.platform is faked as Windows, so the real app lookup cannot run on this machine.
    monkeypatch.setattr(discovery, "obsidian_app", lambda *_: Path("/stub/Obsidian.exe"))
    selected = installation.config_path()
    existing = home / "AppData/Local/UniBrain/installations" / selected.name
    return selected, existing


def test_new_installation_keeps_process_location(paths):
    selected, existing = paths
    assert installation.config_path() == selected
    assert not selected.exists() and not existing.exists()


def test_existing_profile_connection_is_reused_without_copying(paths):
    selected, existing = paths
    existing.parent.mkdir(parents=True)
    payload = {"version": 1, "vault": str(existing.parent / "vault")}
    existing.write_text(json.dumps(payload), encoding="utf-8")
    assert installation.config_path() == existing
    assert installation.load() == payload
    assert not selected.exists()


def test_explicit_process_settings_take_precedence_even_when_invalid(paths):
    selected, existing = paths
    for path in (selected, existing):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[]", encoding="utf-8")
    assert installation.config_path() == selected
    with pytest.raises(ValueError, match="Invalid installation settings"):
        installation.load()


def test_unrelated_checkout_binding_is_not_selected(paths):
    selected, existing = paths
    existing.parent.mkdir(parents=True)
    (existing.parent / "another-checkout.json").write_text("{}", encoding="utf-8")
    assert installation.config_path() == selected


def test_profile_recovery_marker_still_blocks_operations(paths):
    _, existing = paths
    existing.parent.mkdir(parents=True)
    existing.with_suffix(".pending.json").write_text("{}", encoding="utf-8")
    assert installation.config_path() == existing
    assert gate.status(index=None)["stage"] == "recovery"


def test_process_recovery_marker_takes_precedence_over_profile_settings(paths):
    selected, existing = paths
    selected.parent.mkdir(parents=True)
    selected.with_suffix(".pending.json").write_text("{}", encoding="utf-8")
    existing.parent.mkdir(parents=True)
    existing.write_text(json.dumps({"version": 1}), encoding="utf-8")
    assert installation.config_path() == selected
    assert gate.status(index=None)["stage"] == "recovery"


def test_corrupt_profile_settings_are_not_ignored(paths):
    _, existing = paths
    existing.parent.mkdir(parents=True)
    existing.write_text("[]", encoding="utf-8")
    assert gate.status(index=None)["stage"] == "repair"


def test_existing_binding_does_not_bypass_missing_obsidian(paths, monkeypatch):
    _, existing = paths
    existing.parent.mkdir(parents=True)
    existing.write_text(json.dumps({"version": 1}), encoding="utf-8")
    monkeypatch.setattr(discovery, "obsidian_app", lambda *_: None)
    assert gate.status(index=None)["ready"] is False
    assert gate.status(index=None)["stage"] == "obsidian"


def test_permission_denial_reports_access_instead_of_damaged_setup(monkeypatch):
    def denied(*_args, **_kwargs):
        raise PermissionError("client cannot open vault lock")

    monkeypatch.setattr(gate, "_status", denied)
    state = gate.status(index=None)
    assert state["ready"] is False
    assert state["stage"] == "vault-access"
    assert "read/write access" in state["next_action"]
    assert "Do not reset or rebind" in state["next_action"]
