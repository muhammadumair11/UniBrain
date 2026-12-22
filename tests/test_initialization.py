"""Strict setup integration tests; all state and example vaults are temporary."""

import json
import threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from io import BytesIO
from types import SimpleNamespace

import pytest
from support.setup_fixtures import complete, run

from brain.app.bus import dispatch
from brain.app.session import Session
from brain.entrypoints.cli import main as cli
from brain.onboarding import choices, gate, vault
from brain.onboarding.setup import binding, discovery, guides
from brain.onboarding.setup import env as setup_env
from brain.onboarding.setup import flow as setup_flow
from brain.onboarding.setup import local as installation
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.steps import obsidian_install
from brain.secrets import store as secret_store
from brain.secrets import terminal


def test_no_app_and_no_binding_fail_closed(local, monkeypatch):
    monkeypatch.setattr(discovery, "obsidian_app", lambda *_: None)
    result = gate.check(None, "find", index=None)
    assert result["data"]["stage"] == "obsidian"
    monkeypatch.setattr(discovery, "obsidian_app", lambda *_: "installed")
    assert gate.check(None, "find", index=None)["data"]["stage"] == "vault"
    assert cli.main(["find", "anything"]) == 1


def test_normal_commands_and_direct_dispatch_are_blocked(initialized):
    for name, arguments in (
        ("find", {"query": "anything"}),
        ("write", {"content": {"type": "note", "title": "Bypass"}}),
        ("dashboard overview", {}),
        ("session_start", {}),
        ("route", {"request": "remember this"}),
    ):
        result = dispatch(Session(initialized, "ai:test"), name, arguments)
        assert not result["ok"], result
        assert result["errors"][0]["code"] == "setup-required", result


def test_single_binding_and_no_path_override(initialized, local):
    assert installation.bound_vault() == initialized
    second = local / "second"
    vault.create(second, vault.TEMPLATE_ROOT, "Example", "test-password")
    with pytest.raises(ValueError, match="already has a vault"):
        binding.bind(Env.current(), second)
    assert cli.main(["--vault", str(second), "onboarding"]) == 1
    assert not gate.check(second, "find", index=None)["ok"]
    assert cli.main(["onboarding"]) == 0
    assert cli.main(["dashboard", "open", "--no-browser"]) == 1


def test_source_tree_cannot_be_vault(local):
    with pytest.raises(ValueError, match="outside"):
        installation.validate_location(installation.installation_root() / "personal")


def test_scope_and_owner_approval_are_preserved(initialized):
    bad = dispatch(
        Session(initialized, "ai:test"),
        "onboarding_submit",
        {
            "content": {"type": "task", "title": "Unrelated work"},
        },
    )
    assert not bad["ok"] and bad["errors"][0]["code"] == "onboarding-scope"
    result = dispatch(
        Session(initialized, "ai:test"),
        "onboarding_submit",
        {
            "content": {"type": "value", "title": "Honesty", "statement": "Be honest"},
        },
    )
    assert result["ok"] and result["data"]["proposal_id"], result
    assert not list((initialized / "01 Me/Values").glob("*.md"))
    # An AI's finish is only a preview for the owner's decision in chat (D19); nothing finishes.
    preview = dispatch(Session(initialized, "ai:test"), "onboarding_finish", {})
    assert preview["ok"] and preview["data"]["command"] == "onboarding_finish", preview
    assert choices.decisions(initialized).get("finished") != "confirmed"
    denied = dispatch(
        Session(initialized, "owner"),
        "onboarding_decide",
        {
            "item": "profile:name",
            "decision": "declined",
        },
    )
    assert not denied["ok"]


def test_edit_existing_profile_and_resume(initialized):
    result = run(
        initialized,
        "onboarding_submit",
        content={
            "type": "profile",
            "title": "Example profile",
            "name": "Example Owner",
        },
    )
    # A new Session discovers the same incomplete profile without normal find/read access.
    state = gate.status(initialized, index=None)
    row = next(row for row in state["pending"] if row["id"] == "profile:timezone")
    ref = row["existing_records"][0]["path"]
    run(initialized, "onboarding_edit", ref=ref, name="timezone", value="UTC")
    assert "profile:timezone" not in {
        row["id"] for row in gate.status(initialized, index=None)["pending"]
    }
    assert result["ok"]


def test_complete_unlock_and_missing_requirements_relock(initialized, monkeypatch):
    complete(initialized)
    assert gate.status(initialized, index=None)["stage"] == "finish"
    assert gate.check(initialized, "find", index=None) is not None
    run(initialized, "onboarding_finish")
    assert gate.status(initialized, index=None)["ready"] is True
    assert dispatch(Session(initialized, "ai:test"), "find", {"query": "Learning"})["ok"]
    from brain.history.changelog import FileChange
    from brain.kernel.context import RequestContext
    from brain.write import queue

    queue.propose(
        initialized,
        op="test",
        by="ai:test",
        note_id=None,
        details={},
        summary="Later proposal",
        files=[FileChange("06 Notes/Later.md", None, "# Later\n")],
        context=RequestContext("ai:test"),
    )
    assert gate.status(initialized, index=None)[
        "ready"
    ]  # normal post-setup proposals do not restart setup
    monkeypatch.setattr(discovery, "obsidian_app", lambda *_: None)
    assert gate.check(initialized, "find", index=None)["data"]["stage"] == "obsidian"
    monkeypatch.setattr(discovery, "obsidian_app", lambda *_: "installed")
    (initialized / "01 Me/Values/Learning.md").unlink()
    assert not gate.status(initialized, index=None)["ready"]


def test_pending_approval_prevents_unlock(initialized):
    complete(initialized)
    from brain.history.changelog import FileChange
    from brain.kernel.context import RequestContext
    from brain.write import queue

    queue.propose(
        initialized,
        op="test",
        by="ai:test",
        files=[FileChange("06 Notes/Extra.md", None, "# Extra\n")],
        note_id=None,
        details={},
        summary="Example pending proposal",
        context=RequestContext("ai:test"),
    )
    assert gate.status(initialized, index=None)["stage"] == "approvals"
    assert not dispatch(Session(initialized, "owner"), "onboarding_finish", {})["ok"]


def test_corrupt_and_missing_state_stays_locked(initialized):
    (initialized / choices.DECISIONS).write_text("broken", encoding="utf-8")
    assert gate.check(initialized, "find", index=None)["data"]["stage"] == "repair"
    (initialized / choices.DECISIONS).unlink()
    assert gate.status(initialized, index=None)["stage"] == "onboarding"
    installation.config_path().write_text("[]", encoding="utf-8")
    assert gate.check(initialized, "find", index=None)["data"]["stage"] == "repair"


def test_gate_and_setup_status_agree_on_missing_name_and_password(local, monkeypatch):
    # The same installation state must yield the same next action from both sources of truth.
    monkeypatch.setattr(obsidian_install, "find_obsidian", lambda env: {"path": "stub-obsidian"})
    root = local / "no-name"
    root.mkdir()
    vault.create(root, vault.TEMPLATE_ROOT, "Example", "test-password")
    binding.bind(Env.current(), root)
    (root / "_brain/owner.json").unlink()
    (root / secret_store.CONFIG).unlink()
    gate_state = gate.status(root, index=None)
    flow_state = setup_flow.status(Env.current())
    assert gate_state["stage"] == "identity"
    assert flow_state["next_step"] == "identity"
    assert gate_state["next_action"] == flow_state["next_action"]
    (root / "_brain/owner.json").write_text(
        json.dumps({"name": "Example"}) + "\n", encoding="utf-8"
    )
    gate_state = gate.status(root, index=None)
    flow_state = setup_flow.status(Env.current())
    assert gate_state["stage"] == "password"
    assert flow_state["next_step"] == "master-password"
    assert gate_state["next_action"] == flow_state["next_action"]


def test_setup_apply_no_longer_offers_opening_obsidian(local):
    root = local / "no-open-step"
    root.mkdir()
    vault.create(root, vault.TEMPLATE_ROOT, "Example", "test-password")
    binding.bind(Env.current(), root)
    assert cli.main(["setup_apply", "obsidian-open"]) == 1
    assert gate.status(root, index=None)["stage"] == "onboarding"


def test_empty_folder_supported(local):
    root = local / "manual-empty-folder"
    root.mkdir()
    vault.create(root, vault.TEMPLATE_ROOT, "Example", "test-password")
    binding.bind(Env.current(), root)
    assert gate.status(root, index=None)["stage"] == "onboarding"
    assert gate.check(root, "find", index=None) is not None


def test_settings_stay_outside_checkout(initialized):
    settings = json.loads(installation.config_path().read_text(encoding="utf-8"))
    assert settings == {"version": 1, "vault": str(initialized)}
    assert not installation.config_path().is_relative_to(installation.installation_root())


def test_live_dashboard_all_routes_stay_locked(initialized):
    from brain.interfaces.dashboard_server import handler

    with ThreadingHTTPServer(("127.0.0.1", 0), handler(initialized, "test", "unused")) as server:
        authority = f"127.0.0.1:{server.server_port}"
        server.RequestHandlerClass = handler(initialized, "test", authority)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for route in (
                "/",
                "/city",
                "/city-data",
                "/record",
                "/file",
                "/history",
                "/activity",
                "/reflection",
            ):
                connection = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
                try:
                    connection.request("GET", "/test" + route)
                except PermissionError:
                    pytest.skip(
                        "This sandbox blocks local sockets; in-memory HTTP is tested separately."
                    )
                result = connection.getresponse()
                assert result.status == 423
                data = json.loads(result.read())
                assert data["errors"][0]["code"] == "setup-required"
                connection.close()
        finally:
            server.shutdown()
            thread.join(timeout=5)


def test_mcp_callbacks_explain_lock_and_keep_setup_discoverable(initialized, monkeypatch):
    from mcp_types import CallToolRequestParams

    from brain.interfaces import mcp_server

    callbacks = {}
    real_server = mcp_server.Server

    def capture_server(*args, **kwargs):
        callbacks.update(kwargs)
        return real_server(*args, **kwargs)

    monkeypatch.setattr(mcp_server, "Server", capture_server)

    async def run_inline(function, *args):
        return function(*args)

    # The engine callback is synchronous work. Avoid an event loop's socketpair in
    # sandboxes that prohibit even loopback connections; exercise the real callback.
    monkeypatch.setattr(mcp_server.anyio.to_thread, "run_sync", run_inline)
    mcp_server.make_server(installation.installation_root(), "test")
    context = SimpleNamespace(request=None)

    async def check():
        tools = await callbacks["on_list_tools"](context, None)
        names = {tool.name for tool in tools.tools}
        assert "onboarding" in names and "onboarding_submit" in names
        # onboarding_finish is offered as a preview; the owner's own approval tool never is.
        assert "review_approve" not in names and "review approve" not in names
        result = await callbacks["on_call_tool"](
            context, CallToolRequestParams(name="find", arguments={"query": "anything"})
        )
        assert result.is_error
        assert result.structured_content["data"]["stage"] == "onboarding"
        setup = await callbacks["on_call_tool"](
            context, CallToolRequestParams(name="onboarding", arguments={})
        )
        assert not setup.is_error and not setup.structured_content["data"]["ready"]

    coroutine = check()
    with pytest.raises(StopIteration):
        coroutine.send(None)


def test_dashboard_http_requests_are_blocked_without_network(initialized):
    from brain.interfaces.dashboard_server import handler

    class Connection:
        def __init__(self, request):
            self.incoming = BytesIO(request)
            self.outgoing = BytesIO()

        def makefile(self, *args):
            return self.incoming

        def sendall(self, data):
            self.outgoing.write(data)

    for route in (
        "/",
        "/city",
        "/city-data",
        "/record",
        "/file",
        "/history",
        "/activity",
        "/reflection",
    ):
        connection = Connection(
            f"GET /test{route} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n".encode()
        )
        handler(initialized, "test", "localhost")(connection, ("127.0.0.1", 0), SimpleNamespace())
        headers, body = connection.outgoing.getvalue().split(b"\r\n\r\n", 1)
        assert b"423" in headers.partition(b"\r\n")[0]
        assert json.loads(body)["errors"][0]["code"] == "setup-required"


def test_cli_noninteractive_submit_cannot_impersonate_owner(initialized, monkeypatch, capsys):
    monkeypatch.setattr(terminal, "interactive", lambda: False)
    assert (
        cli.main(
            [
                "onboarding_submit",
                json.dumps(
                    {
                        "type": "value",
                        "title": "Honesty",
                        "statement": "Be honest",
                    }
                ),
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["data"]["proposal_id"]
    assert not list((initialized / "01 Me/Values").glob("*.md"))
    assert cli.main(["onboarding_finish"]) == 0
    finish = json.loads(capsys.readouterr().out)
    assert finish["data"]["command"] == "onboarding_finish" and "preview" in finish["data"]
    assert choices.decisions(initialized).get("finished") != "confirmed"


def test_release_excludes_local_instructions_and_state(local):
    import zipfile

    archive = local / "release.zip"
    vault.build_zip(installation.installation_root(), archive)
    with zipfile.ZipFile(archive) as package:
        paths = set(package.namelist())
    assert "AGENTS.md" not in paths and "CLAUDE.md" not in paths
    assert "docs/ai/START.md" in paths
    assert "src/brain/interfaces/vault_city.html" in paths
    assert "Open UniBrain City.cmd" in paths
    assert ".gitignore" in paths
    assert "src/brain/onboarding/gate.py" in paths
    assert not any("decisions.json" in path or "installations/" in path for path in paths)


def test_owner_can_repair_damaged_decisions_without_losing_answers(initialized, monkeypatch):
    run(
        initialized,
        "onboarding_submit",
        content={
            "type": "profile",
            "title": "Example profile",
            "name": "Example Owner",
        },
    )
    (initialized / choices.DECISIONS).write_text("broken", encoding="utf-8")
    monkeypatch.setattr(guides, "provision", lambda *_: None)
    monkeypatch.setattr(terminal, "interactive", lambda: True)
    monkeypatch.setattr(setup_env, "open_url", lambda url: True)
    answers = iter(["REPAIR ONBOARDING", "yes"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert cli.main(["setup", "--rebind"]) == 0
    assert gate.status(initialized, index=None)["stage"] == "onboarding"
    assert (initialized / "01 Me/Example profile.md").is_file()
    from brain.history.changelog import read_log

    assert any(change.op == "onboarding_repair" for change in read_log(initialized))
