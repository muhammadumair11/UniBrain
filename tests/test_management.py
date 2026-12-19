"""Lifecycle and terminal UI journeys use disposable vaults and local settings."""

import json
import shutil

import pytest

from brain.app import registry
from brain.entrypoints.cli import main as cli
from brain.entrypoints.cli import owner_actions as management_actions
from brain.entrypoints.cli.parser import Parser
from brain.index.store import Index
from brain.interfaces import owner_steps
from brain.interfaces.interaction import Owner
from brain.onboarding import management, vault
from brain.onboarding.setup import binding, discovery, guides
from brain.onboarding.setup import local as installation
from brain.onboarding.setup.env import Env
from brain.secrets import terminal


@pytest.fixture
def managed(tmp_path, monkeypatch):
    root = tmp_path / "test-vault"
    vault._write_tree(root, vault._template_files(vault.TEMPLATE_ROOT))
    monkeypatch.setattr(installation, "config_path", lambda: tmp_path / "settings/install.json")
    monkeypatch.setattr(discovery, "obsidian_app", lambda *_: "installed")
    monkeypatch.setattr(guides, "provision", lambda *_: None)
    monkeypatch.setattr(terminal, "interactive", lambda: True)
    monkeypatch.setattr("brain.onboarding.setup.clients.detected", lambda *_: {})
    monkeypatch.setattr(installation, "installation_root", lambda: tmp_path / "source")
    binding.bind(Env.current(), root)
    return root


def put(root, name, value="test data"):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value)
    return path


@pytest.mark.parametrize("scope", ["content", "cache", "settings", "onboarding", "vault"])
def test_reset_scopes_preserve_expected_information(managed, scope):
    root = managed
    put(root, "06 Notes/Example.md")
    put(root, "01 Me/Profile.md")
    put(root, "_brain/secrets/Example.json")
    put(root, "_brain/index/cache.db")
    put(root, "_brain/dial.yaml", "mode: balanced")
    put(root, "_brain/changelog/test.jsonl")
    result = management.execute(management.plan(scope))
    assert result["completed"] == scope
    assert (root / "06 Notes/Example.md").exists() == (scope not in {"content", "vault"})
    assert (root / "01 Me/Profile.md").exists() == (scope != "vault")
    assert (root / "_brain/secrets/Example.json").exists() == (scope != "vault")
    assert not (root / "_brain/index/cache.db").exists()
    assert (root / "_brain/dial.yaml").exists() == (scope not in {"settings", "vault"})
    assert installation.bound_vault() == root
    assert (root / "Home.md").is_file()
    assert (root / "_brain/types/note.yaml").is_file()
    assert (root / ".obsidian/core-plugins.json").is_file()
    assert not management.journal_path().exists()


def test_preview_is_read_only_and_changes_require_fresh_review(managed):
    path = put(managed, "06 Notes/Example.md")
    selected = management.plan("content")
    assert path.read_text() == "test data"
    path.write_text("Owner edited after preview")
    with pytest.raises(ValueError, match="changed after preview"):
        management.execute(selected)
    assert path.read_text() == "Owner edited after preview"


@pytest.mark.parametrize("scope", ["vault", "everything"])
def test_reset_after_setup_tolerates_service_heartbeat_and_stops_service(
    managed, monkeypatch, scope
):
    from brain.onboarding.service_discovery import DISCOVERY

    heartbeat = put(managed, DISCOVERY, '{"heartbeat":1,"instance":"example"}')
    selected = management.plan(scope)
    heartbeat.write_text('{"heartbeat":2,"instance":"example"}')
    stopped = []

    def stop(root, **_):
        stopped.append(root)
        heartbeat.unlink(missing_ok=True)

    monkeypatch.setattr(management.run, "stop_service", stop)
    management.execute(selected)
    assert stopped == [managed]
    assert not heartbeat.exists()
    assert managed.exists() == (scope == "vault")


@pytest.mark.parametrize("scope", ["vault", "everything"])
@pytest.mark.parametrize("existing_layout", [True, False])
def test_full_reset_clears_current_window_layout_and_late_runtime_files(
    managed, scope, existing_layout
):
    if existing_layout:
        put(managed, ".obsidian/workspace.json", '{"open":"Home.md"}')
    selected = management.plan(scope)
    layout = put(managed, ".obsidian/workspace.json", '{"open":"Another tab"}')
    request = put(managed, "_brain/runtime/approval-request.json", '{"id":"example"}')
    management.execute(selected)
    assert not layout.exists()
    assert not request.exists()
    assert managed.exists() == (scope == "vault")


@pytest.mark.parametrize(
    "name",
    [
        "06 Notes/Example.md",
        ".obsidian/core-plugins.json",
        "_brain/privacy.yaml",
        "_brain/queue/new-proposal.md",
    ],
)
def test_reset_still_blocks_real_changes_and_names_the_file(managed, name):
    selected = management.plan("vault")
    changed = put(managed, name, "Changed after review")
    with pytest.raises(ValueError, match="changed after preview") as error:
        management.execute(selected)
    assert name in str(error.value)
    assert changed.read_text() == "Changed after review"
    assert not management.journal_path().exists()


@pytest.mark.parametrize("scope", ["disconnect", "everything"])
def test_missing_vault_can_be_forgotten_without_recreating_it(managed, scope):
    shutil.rmtree(managed)
    management.execute(management.plan(scope))
    assert not managed.exists()
    assert installation.bound_vault() is None


def test_disconnect_keeps_notes_and_everything_removes_vault(managed):
    path = put(managed, "06 Notes/Example.md")
    management.execute(management.plan("disconnect"))
    assert path.read_text() == "test data"
    assert installation.bound_vault() is None
    binding.bind(Env.current(), managed)
    management.execute(management.plan("everything"))
    assert not managed.exists()
    assert installation.bound_vault() is None


def test_interrupted_reset_rolls_back_on_recovery(managed, monkeypatch):
    path = put(managed, "06 Notes/Example.md")
    put(managed, "06 Notes/Second.md")
    selected = management.plan("content")
    original = management._read
    original_replace = management.fileio.replace
    count = 0

    def interrupt(root, relative, text):
        nonlocal count
        if relative.endswith(".pending.json"):
            count += 1
            if count == 2:
                raise KeyboardInterrupt("simulated interruption")
        return original_replace(root, relative, text)

    monkeypatch.setattr(management.fileio, "replace", interrupt)
    with pytest.raises(KeyboardInterrupt):
        management.execute(selected)
    assert management.state()["stage"] == "recovery"
    monkeypatch.setattr(management.fileio, "replace", original_replace)
    assert management.recover()["recovered"]
    assert path.read_text() == "test data"
    assert original(path) == b"test data"
    assert not management.journal_path().exists()


def test_owner_boundary_and_cli_ai_cannot_launch_management(managed, monkeypatch, capsys):
    # The terminal management app was retired (plan/19, D19); maintenance still needs a decision.
    monkeypatch.setattr(terminal, "interactive", lambda: False)
    assert cli.main(["manage"]) != 0
    with pytest.raises(ValueError, match="Confirm the exact maintenance"):
        management.execute(management.plan("content"))


def test_registration_has_no_local_commands_in_mcp_catalog():
    Parser().parse_args(["types"])
    assert "manage" not in registry.local_commands()
    assert "manage" not in registry.engine_commands()
    assert "reset everything" not in registry.engine_commands()
    assert registry.engine_commands()["onboarding_finish"].requires_confirmation


def test_missing_vault_setup_recreates_only_on_explicit_choice(managed, monkeypatch):
    shutil.rmtree(managed)
    answers = iter(["0"])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    monkeypatch.setattr(discovery, "discover_obsidian", lambda *_: "installed")
    assert cli.main(["setup"]) == 0
    assert not managed.exists()


def test_cli_json_preview_can_run_without_owner_terminal(managed, capsys, monkeypatch):
    monkeypatch.setattr(terminal, "interactive", lambda: False)
    result = cli.main(["--json", "reset", "content", "--dry-run"])
    assert result == 0
    assert json.loads(capsys.readouterr().out)["data"]["operation"] == "content"


def test_cancel_reset_does_not_remove_content(managed):
    path = put(managed, "06 Notes/Example.md")

    class Answers:
        def ask(self, label, *, secret=False):
            return "n" if "backup" in label else "WRONG"

        def tell(self, text):
            pass

    result = owner_steps.reset_flow("content", ui=Owner(Answers()))
    assert result["data"]["cancelled"]
    assert path.exists()


def test_forget_removes_shadow_history_but_keeps_other_current_notes(managed):
    selected = put(
        managed, "06 Notes/Selected.md", "---\ntype: note\ntitle: Selected\n---\nPrivate text"
    )
    other = put(managed, "06 Notes/Other.md")
    put(managed, "_brain/state/blobs/old", "Private text")
    put(
        managed,
        "_brain/changelog/example.jsonl",
        json.dumps({"files": [{"path": "06 Notes/Selected.md", "before": "Private text"}]}) + "\n",
    )
    put(managed, ".git/old-history", "Private text")
    management.execute(management.record_plan("Selected", forget=True))
    assert not selected.exists()
    assert other.exists()
    assert not (managed / "_brain/state/blobs/old").exists()
    assert not (managed / "_brain/changelog/example.jsonl").exists()
    assert not (managed / ".git/old-history").exists()


def test_records_plan_removes_only_selected_records(managed):
    selected = put(managed, "06 Notes/Selected.md", "---\ntype: note\ntitle: Selected\n---\nOne")
    also = put(managed, "06 Notes/Also.md", "---\ntype: note\ntitle: Also\n---\nTwo")
    other = put(managed, "06 Notes/Other.md", "---\ntype: note\ntitle: Other\n---\nThree")
    put(managed, "_brain/changelog/example.jsonl", "{}\n")
    plan = management.records_plan(
        ["06 Notes/Selected.md", "06 Notes/Also.md", "06 Notes/Selected.md"]
    )
    assert plan.scope == "delete-records"
    removed = {path for path, value in plan.changes.items() if value is None}
    assert removed == {selected, also}
    management.execute(plan)
    assert not selected.exists()
    assert not also.exists()
    assert other.exists()
    assert (managed / "_brain/changelog/example.jsonl").exists()


def test_records_execute_records_history_and_updates_observed_state(managed):
    from brain.history import changelog, observe

    put(managed, "06 Notes/Keep.md", "---\ntype: note\ntitle: Keep\n---\nKeep")
    selected = "---\ntype: note\ntitle: Selected\n---\nRemove"
    put(managed, "06 Notes/Selected.md", selected)
    observe.observe(Index(managed))
    assert observe.pending_count(managed, index_fresh=False) == 0
    management.execute(management.records_plan(["06 Notes/Selected.md"]))
    assert observe.pending_count(managed, index_fresh=False) == 0
    change = list(changelog.read_log(managed))[-1]
    assert change.op == "delete-records"
    assert change.by == "owner"
    assert [(item.path, item.before, item.after) for item in change.files] == [
        ("06 Notes/Selected.md", selected, None)
    ]


def test_records_plan_refuses_missing_or_ambiguous_references(managed):
    put(managed, "06 Notes/One.md", "---\ntype: note\ntitle: Same\n---\n")
    put(managed, "06 Notes/Two.md", "---\ntype: note\ntitle: Same\n---\n")
    with pytest.raises(ValueError, match="unambiguous"):
        management.records_plan(["06 Notes/Missing.md"])
    with pytest.raises(ValueError, match="unambiguous"):
        management.records_plan(["Same"])
    with pytest.raises(ValueError, match="at least one"):
        management.records_plan([])


def test_typer_preserves_list_options_json_values_and_nested_commands():
    parser = Parser()
    assert parser.parse_args(["find", "garden", "--types", "project", "note"]).types == [
        "project",
        "note",
    ]
    assert parser.parse_args(["update_field", "Garden", "done", "false"]).value is False
    assert (
        parser.parse_args(["--client", "sample", "operations", "list"])._command
        == "operations list"
    )
    assert parser.parse_args(["template", "note", "--json"]).format == "json"
    assert parser.parse_args(["maintenance", "records", "A", "B"]).refs == ["A", "B"]


def test_disconnect_edits_only_its_client_entry(managed, monkeypatch, tmp_path):
    from brain.history.state import digest
    from brain.onboarding import integration_cleanup
    from brain.onboarding.setup import clients

    config = tmp_path / "client.json"
    key = "unibrain_" + digest(str(managed))[:8]
    other = {"command": "other-program", "env": {"PRIVATE": "keep this"}}
    config.write_text(
        json.dumps(
            {
                "mcpServers": {key: clients.command(managed, "claude-code"), "unrelated": other},
                "theme": "dark",
            }
        )
    )
    monkeypatch.setattr(clients, "detected", lambda *_: {"claude-code": config})
    # Avoid using this checkout's generated discovery files as test cleanup targets.
    monkeypatch.setattr(installation, "installation_root", lambda: tmp_path / "source")
    changes = integration_cleanup.prepare(managed)
    updated = json.loads(changes[config])
    assert updated == {"mcpServers": {"unrelated": other}, "theme": "dark"}
    assert "PRIVATE" in config.read_text()  # Planning did not mutate the configuration.


def test_disconnect_refuses_to_overwrite_edited_client_entry(managed, monkeypatch, tmp_path):
    from brain.history.state import digest
    from brain.onboarding import integration_cleanup
    from brain.onboarding.setup import clients

    config = tmp_path / "client.json"
    key = "unibrain_" + digest(str(managed))[:8]
    config.write_text(json.dumps({"mcpServers": {key: {"command": "owner-edited"}}}))
    monkeypatch.setattr(clients, "detected", lambda *_: {"claude-code": config})
    with pytest.raises(ValueError, match="edited"):
        integration_cleanup.prepare(managed)
    assert "owner-edited" in config.read_text()


def test_a_stop_request_wins_over_a_fresh_service_heartbeat(managed):
    """The old approval service is gone; its marker is only cleaned up. A marker that asks the
    service to stop never counts as a running service, however fresh its heartbeat."""
    import time

    from brain.onboarding import service_discovery as marker

    running = {
        "instance": "old-service",
        "owner_service": True,
        "protocol": marker.PROTOCOL,
        "heartbeat": time.time(),
    }
    marker.write(managed, marker.DISCOVERY, running)
    assert marker.active(managed)
    marker.write(managed, marker.DISCOVERY, {**running, "stop_requested": True})
    assert marker.read(managed)["stop_requested"] is True
    assert not marker.active(managed)


def test_guided_settings_apply_the_users_explicit_choices(managed):
    class Answers:
        def __init__(self):
            self.values = iter(["3", "3", "Use stricter privacy"])

        def ask(self, label, *, secret=False):
            return next(self.values)

        def tell(self, text):
            pass

    result = management_actions.run("settings edit", ui=Owner(Answers()))
    assert result["ok"], result
    assert result["data"]["applied"] is True
    assert "strict" in (managed / "_brain/privacy.yaml").read_text(encoding="utf-8")
    assert result["change_id"]


def test_content_reset_keeps_boundary_and_secret_metadata_in_content_folders(managed):
    boundary = put(
        managed,
        "06 Notes/Boundaries.md",
        "---\ntype: note\ntitle: Boundaries\ntags: [ai-boundaries]\n---\nAsk first.",
    )
    credential = put(
        managed, "10 Vault/Credential.md", "---\ntype: secret\ntitle: Credential\n---\n"
    )
    other = put(managed, "06 Notes/Example.md")
    management.execute(management.plan("content"))
    assert boundary.exists()
    assert credential.exists()
    assert not other.exists()
