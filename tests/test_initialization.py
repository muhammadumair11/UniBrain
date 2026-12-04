"""Strict setup integration tests; all state and example vaults are temporary."""

import json
import threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from io import BytesIO
from types import SimpleNamespace

import pytest

from brain.interfaces import cli
from brain.interfaces.commands import Session
from brain.interfaces.dispatch import dispatch
from brain.onboarding import gate, installation, recipe, vault
from brain.onboarding.installation import obsidian as detect_obsidian
from brain.self.safeguards import FEATURES


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setattr(installation, "config_path", lambda: tmp_path / "local/install.json")
    monkeypatch.setattr(installation, "obsidian", lambda: "installed-obsidian")
    monkeypatch.delenv("UNIBRAIN_VAULT", raising=False)
    monkeypatch.delenv("BRAIN_VAULT", raising=False)
    return tmp_path


@pytest.fixture
def initialized(local):
    root = local / "vault"
    vault.create(root, vault.TEMPLATE_ROOT, "Example Owner", "test-only-password")
    installation.bind(root)
    gate.save_decision(root, "opened", "confirmed")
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
    progress = recipe.progress(root, Session(root, "owner").registry)
    for item in progress["pending"]:
        run(
            root,
            "onboarding_decide",
            item=item["id"],
            decision="confirmed" if item["required"] else "declined",
        )


def test_no_app_and_no_binding_fail_closed(local, monkeypatch):
    monkeypatch.setattr(installation, "obsidian", lambda: None)
    result = gate.check(None, "find")
    assert result["data"]["stage"] == "obsidian"
    monkeypatch.setattr(installation, "obsidian", lambda: "installed")
    assert gate.check(None, "find")["data"]["stage"] == "vault"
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
        installation.bind(second)
    assert cli.main(["--vault", str(second), "onboarding"]) == 1
    assert not gate.check(second, "find")["ok"]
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
    blocked = dispatch(Session(initialized, "ai:test"), "onboarding_finish", {})
    assert not blocked["ok"]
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
    state = gate.status(initialized)
    row = next(row for row in state["pending"] if row["id"] == "profile:timezone")
    ref = row["existing_records"][0]["path"]
    run(initialized, "onboarding_edit", ref=ref, name="timezone", value="UTC")
    assert "profile:timezone" not in {row["id"] for row in gate.status(initialized)["pending"]}
    assert result["ok"]


def test_complete_unlock_and_missing_requirements_relock(initialized, monkeypatch):
    complete(initialized)
    assert gate.status(initialized)["stage"] == "finish"
    assert gate.check(initialized, "find") is not None
    run(initialized, "onboarding_finish")
    assert gate.status(initialized)["ready"] is True
    assert dispatch(Session(initialized, "ai:test"), "find", {"query": "Learning"})["ok"]
    from brain.history.changelog import FileChange
    from brain.write import queue

    queue.propose(
        initialized,
        op="test",
        by="ai:test",
        note_id=None,
        details={},
        summary="Later proposal",
        files=[FileChange("06 Notes/Later.md", None, "# Later\n")],
    )
    assert gate.status(initialized)["ready"]  # normal post-setup proposals do not restart setup
    monkeypatch.setattr(installation, "obsidian", lambda: None)
    assert gate.check(initialized, "find")["data"]["stage"] == "obsidian"
    monkeypatch.setattr(installation, "obsidian", lambda: "installed")
    (initialized / "01 Me/Values/Learning.md").unlink()
    assert not gate.status(initialized)["ready"]


def test_pending_approval_prevents_unlock(initialized):
    complete(initialized)
    from brain.history.changelog import FileChange
    from brain.write import queue

    queue.propose(
        initialized,
        op="test",
        by="ai:test",
        files=[FileChange("06 Notes/Extra.md", None, "# Extra\n")],
        note_id=None,
        details={},
        summary="Example pending proposal",
    )
    assert gate.status(initialized)["stage"] == "approvals"
    assert not dispatch(Session(initialized, "owner"), "onboarding_finish", {})["ok"]


def test_corrupt_and_missing_state_stays_locked(initialized):
    (initialized / gate.DECISIONS).write_text("broken", encoding="utf-8")
    assert gate.check(initialized, "find")["data"]["stage"] == "repair"
    (initialized / gate.DECISIONS).unlink()
    assert gate.status(initialized)["stage"] == "open-vault"
    installation.config_path().write_text("[]", encoding="utf-8")
    assert gate.check(initialized, "find")["data"]["stage"] == "repair"


def test_opened_must_be_confirmed_and_empty_folder_supported(local):
    root = local / "manual-empty-folder"
    root.mkdir()
    vault.create(root, vault.TEMPLATE_ROOT, "Example", "test-password")
    installation.bind(root)
    assert gate.status(root)["stage"] == "open-vault"
    assert gate.check(root, "onboarding_submit") is not None
    run(root, "onboarding_decide", item="opened", decision="confirmed")
    assert gate.status(root)["stage"] == "onboarding"


def test_settings_stay_outside_checkout(initialized):
    settings = json.loads(installation.config_path().read_text(encoding="utf-8"))
    assert settings == {"version": 1, "vault": str(initialized)}
    assert not installation.config_path().is_relative_to(installation.installation_root())


@pytest.mark.parametrize("answer", ["Y", "yes", " Y ", "n", "", "invalid"])
def test_setup_resumes_open_confirmation_in_same_terminal(local, monkeypatch, capsys, answer):
    root = local / "resume-vault"
    vault.create(root, vault.TEMPLATE_ROOT, "Example Owner", "test-password")
    installation.bind(root)
    owner = (root / "_brain/owner.json").read_bytes()
    monkeypatch.setattr(installation, "provision_discovery", lambda: None)
    monkeypatch.setattr(cli.terminal, "interactive", lambda: True)
    monkeypatch.setattr(
        cli.terminal, "prompt", lambda *a, **kw: pytest.fail("Must not ask for another password")
    )
    opened_urls = []
    monkeypatch.setattr(cli, "_open_obsidian_url", lambda url: opened_urls.append(url))
    answers = iter([answer, "Y"] if answer == "invalid" else [answer])
    prompts = []

    def respond(prompt):
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr("builtins.input", respond)
    assert cli.main(["setup"]) == 0
    confirmed = answer not in {"n", ""}
    assert gate.status(root)["stage"] == ("onboarding" if confirmed else "open-vault")
    assert all("Have you opened this folder" in prompt for prompt in prompts)
    assert len(prompts) == (2 if answer == "invalid" else 1)
    assert len(opened_urls) == 1
    assert (root / "_brain/owner.json").read_bytes() == owner
    output = capsys.readouterr().out
    assert ("From this point onwards, use AI" in output) == confirmed
    if confirmed:
        assert "Copy and send this prompt:" in output
        assert "`uv run unibrain onboarding`" in output
        assert "one question at a time" in output
        assert '"ok":' not in output
    if confirmed:
        assert cli.main(["setup"]) == 0
        assert len(opened_urls) == 1  # Confirmed vaults do not prompt again.
        assert "Copy and send this prompt:" in capsys.readouterr().out
    else:
        monkeypatch.setattr("builtins.input", lambda prompt: "Y")
        assert cli.main(["setup"]) == 0
        assert gate.status(root)["stage"] == "onboarding"


@pytest.mark.parametrize("launch_fails", [False, True])
def test_windows_setup_reaches_prompt_without_browser_controller(local, monkeypatch, launch_fails):
    root = local / "windows-launch-vault"
    vault.create(root, vault.TEMPLATE_ROOT, "Example Owner", "test-password")
    installation.bind(root)
    monkeypatch.setattr(installation, "provision_discovery", lambda: None)
    monkeypatch.setattr(cli.terminal, "interactive", lambda: True)
    monkeypatch.setattr(cli.sys, "platform", "win32")
    monkeypatch.setattr(
        cli.webbrowser, "open", lambda url: pytest.fail("Must not use a waiting browser controller")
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

    def answer(prompt):
        assert launched.wait(timeout=2)
        events.append("prompt")
        assert "Have you opened this folder" in prompt
        return "Y"

    monkeypatch.setattr(cli.os, "startfile", launch, raising=False)
    monkeypatch.setattr("builtins.input", answer)
    assert cli.main(["setup"]) == 0
    assert finished.wait(timeout=2)
    assert events == ["launch", "prompt"]
    assert gate.status(root)["stage"] == "onboarding"


def test_setup_prompt_does_not_wait_for_stalled_obsidian_launch(local, monkeypatch):
    root = local / "stalled-launch-vault"
    vault.create(root, vault.TEMPLATE_ROOT, "Example Owner", "test-password")
    installation.bind(root)
    monkeypatch.setattr(installation, "provision_discovery", lambda: None)
    monkeypatch.setattr(cli.terminal, "interactive", lambda: True)
    monkeypatch.setattr(cli.sys, "platform", "win32")
    launched = threading.Event()
    release = threading.Event()
    finished = threading.Event()

    def stalled_launch(url):
        launched.set()
        try:
            assert release.wait(timeout=15)
        finally:
            finished.set()

    def answer(prompt):
        assert launched.wait(timeout=2)
        assert not finished.is_set()
        assert "Have you opened this folder" in prompt
        return "Y"

    monkeypatch.setattr(cli.os, "startfile", stalled_launch, raising=False)
    monkeypatch.setattr("builtins.input", answer)
    try:
        assert cli.main(["setup"]) == 0
        assert not finished.is_set()
        assert gate.status(root)["stage"] == "onboarding"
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
    monkeypatch.setattr(installation, "provision_discovery", lambda: None)
    monkeypatch.setattr(cli.terminal, "interactive", lambda: True)
    monkeypatch.setattr(cli.terminal, "prompt", lambda *args, **kwargs: "test-password")
    monkeypatch.setattr(cli, "_open_obsidian_url", lambda url: True)
    answers = iter([str(root), "Example Owner", "yes"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert cli.main(["setup"]) == 0
    assert installation.bound_vault() == root
    assert gate.status(root)["stage"] == "onboarding"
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


def test_live_dashboard_all_routes_stay_locked(initialized):
    from brain.interfaces.dashboard_server import handler

    with ThreadingHTTPServer(("127.0.0.1", 0), handler(initialized, "test", "unused")) as server:
        authority = f"127.0.0.1:{server.server_port}"
        server.RequestHandlerClass = handler(initialized, "test", authority)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for route in ("/", "/record", "/file", "/history", "/activity", "/reflection"):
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
        assert "onboarding_finish" not in names and "review_approve" not in names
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

    for route in ("/", "/record", "/file", "/history", "/activity", "/reflection"):
        connection = Connection(
            f"GET /test{route} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n".encode()
        )
        handler(initialized, "test", "localhost")(connection, ("127.0.0.1", 0), SimpleNamespace())
        headers, body = connection.outgoing.getvalue().split(b"\r\n\r\n", 1)
        assert b"423" in headers.partition(b"\r\n")[0]
        assert json.loads(body)["errors"][0]["code"] == "setup-required"


def test_setup_wizard_creates_binds_and_starts_onboarding(local, monkeypatch):
    monkeypatch.setattr(installation, "provision_discovery", lambda: None)
    monkeypatch.setattr(cli.terminal, "interactive", lambda: True)
    monkeypatch.setattr(cli.terminal, "prompt", lambda *args, **kwargs: "test-password")
    monkeypatch.setattr(cli, "_open_obsidian_url", lambda url: True)
    answers = iter(["Example Owner", "yes"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    root = local / "wizard-vault"
    assert cli.main(["setup", str(root)]) == 0
    assert installation.bound_vault() == root
    assert gate.status(root)["stage"] == "onboarding"
    assert (root / ".agents/skills").is_dir()
    assert cli.main(["setup"]) == 0


def test_cli_noninteractive_submit_cannot_impersonate_owner(initialized, monkeypatch, capsys):
    monkeypatch.setattr(cli.terminal, "interactive", lambda: False)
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
    assert cli.main(["onboarding_finish"]) == 1


def test_release_excludes_local_instructions_and_state(local):
    import zipfile

    archive = local / "release.zip"
    vault.build_zip(installation.installation_root(), archive)
    with zipfile.ZipFile(archive) as package:
        paths = set(package.namelist())
    assert "AGENTS.md" not in paths and "CLAUDE.md" not in paths
    assert "docs/ai/START.md" in paths
    assert ".gitignore" in paths
    assert "src/brain/onboarding/gate.py" in paths
    assert not any("decisions.json" in path or "installations/" in path for path in paths)


def test_app_detection_requires_executable_and_preserves_portable_setting(local, monkeypatch):
    monkeypatch.setattr(installation.sys, "platform", "win32")
    monkeypatch.setattr(installation.shutil, "which", lambda name: None)
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("PROGRAMFILES", str(local / "programs"))
    monkeypatch.setenv("PROGRAMFILES(X86)", str(local / "programs-x86"))
    assert detect_obsidian() is None
    executable = local / "Programs/Obsidian/Obsidian.exe"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"test placeholder; never executed")
    assert detect_obsidian() == str(executable)
    executable.unlink()
    portable = local / "Portable/Obsidian.exe"
    portable.parent.mkdir()
    portable.write_bytes(b"test placeholder; never executed")
    installation.set_obsidian(portable)
    assert detect_obsidian() == str(portable)
    root = local / "portable-vault"
    vault.create(root, vault.TEMPLATE_ROOT, "Example", "test-password")
    installation.bind(root)
    assert installation.load()["obsidian"] == str(portable)
    portable.unlink()
    assert detect_obsidian() is None


def test_windows_setup_discovers_and_remembers_nonstandard_app(local, monkeypatch):
    monkeypatch.setattr(installation, "obsidian", lambda: None)
    monkeypatch.setattr(installation.sys, "platform", "win32")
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

    monkeypatch.setattr(installation.subprocess, "run", discover)
    assert installation.discover_obsidian() == str(executable.resolve())
    assert installation.load()["obsidian"] == str(executable.resolve())
    assert calls[0]["timeout"] == 15
    assert detect_obsidian() == str(executable)


@pytest.mark.parametrize("output", ["invalid json", "null", '"wrong shape"', "[]"])
def test_windows_discovery_failure_keeps_setup_locked(local, monkeypatch, output):
    monkeypatch.setattr(installation, "obsidian", lambda: None)
    monkeypatch.setattr(installation.sys, "platform", "win32")
    monkeypatch.setattr(
        installation.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=output),
    )
    assert installation.discover_obsidian() is None
    assert not installation.load()
    assert gate.status()["stage"] == "obsidian"


def test_windows_discovery_timeout_is_recoverable(local, monkeypatch):
    monkeypatch.setattr(installation, "obsidian", lambda: None)
    monkeypatch.setattr(installation.sys, "platform", "win32")

    def timeout(*args, **kwargs):
        raise installation.subprocess.TimeoutExpired("powershell.exe", 15)

    monkeypatch.setattr(installation.subprocess, "run", timeout)
    assert installation.discover_obsidian() is None


def test_setup_prompts_for_undiscovered_app_and_remembers_it(local, monkeypatch):
    monkeypatch.setattr(installation, "provision_discovery", lambda: None)
    monkeypatch.setattr(installation, "discover_obsidian", lambda: None)
    monkeypatch.setattr(cli.terminal, "interactive", lambda: True)
    monkeypatch.setattr(cli.terminal, "prompt", lambda *args, **kwargs: "test-password")
    monkeypatch.setattr(cli, "_open_obsidian_url", lambda url: True)
    executable = local / "Portable/Obsidian.exe"
    executable.parent.mkdir()
    executable.write_bytes(b"test placeholder; never executed")
    answers = iter([f'"{executable}"', "Example Owner", "yes"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    root = local / "new-vault"
    assert cli.main(["setup", str(root)]) == 0
    assert installation.load()["obsidian"] == str(executable.resolve())
    assert installation.bound_vault() == root
    assert gate.status(root)["stage"] == "onboarding"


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
    (initialized / gate.DECISIONS).write_text("broken", encoding="utf-8")
    monkeypatch.setattr(installation, "provision_discovery", lambda: None)
    monkeypatch.setattr(cli.terminal, "interactive", lambda: True)
    monkeypatch.setattr(cli, "_open_obsidian_url", lambda url: True)
    answers = iter(["REPAIR ONBOARDING", "yes"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert cli.main(["setup", "--rebind"]) == 0
    assert gate.status(initialized)["stage"] == "onboarding"
    assert (initialized / "01 Me/Example profile.md").is_file()
    from brain.history.changelog import read_log

    assert any(change.op == "onboarding_repair" for change in read_log(initialized))
