"""Configuration proposals use temporary state and never touch the owner's vault or clients."""

import json
import shutil

import pytest

from brain.agency import dial
from brain.agency.safeguards import FEATURES
from brain.app import registry
from brain.app.bus import dispatch
from brain.app.session import Session
from brain.entrypoints.cli import main as cli
from brain.entrypoints.cli.invocation import needs_owner_terminal
from brain.history import changelog
from brain.index.store import Index
from brain.kernel.io import fileio
from brain.onboarding import choices, gate, vault
from brain.onboarding.setup import clients
from brain.orchestration import approval
from brain.secrets import terminal
from brain.write import queue


@pytest.fixture
def root(tmp_path, monkeypatch):
    target = tmp_path / "vault"
    shutil.copytree(vault.TEMPLATE_ROOT, target)
    monkeypatch.setattr(gate, "check", lambda *_, **__: None)
    return target


def ai(root, command, **arguments):
    result = dispatch(Session(root, "ai:test"), command, arguments)
    assert result["ok"], result
    return result["data"]


def accept(root, data):
    return approval.approve(Index(root), data["proposal_id"], by="owner")


@pytest.mark.parametrize(
    ("command", "arguments", "path"),
    [
        ("dial set", {"mode": "focus", "critic": "brutal"}, "_brain/dial.yaml"),
        ("onboarding_privacy", {"profile": "strict"}, "_brain/privacy.yaml"),
        ("self setup", {"feature": "mirror", "enable": True}, "_brain/self.yaml"),
    ],
)
def test_settings_wait_for_owner(root, command, arguments, path):
    before = fileio.read_text(root, path)
    result = ai(root, command, **arguments)
    assert fileio.read_text(root, path) == before
    assert result["review"]["version"] == 1
    assert result["review"]["status"] == "pending"
    assert (
        "| Setting | Current | Available options | Proposed selection | Effect |"
        in result["review"]["table_markdown"]
    )
    with pytest.raises(queue.ReviewError):
        approval.approve(Index(root), result["proposal_id"], by="ai:test")
    assert accept(root, result).status is queue.ProposalStatus.APPLIED
    assert fileio.read_text(root, path) != before


def test_batch_is_atomic_and_stale_changes_require_review(root):
    data = ai(
        root,
        "configuration propose",
        choices={"dial": {"mode": "explore"}, "privacy": {"profile": "strict"}},
        reason="Owner choices",
    )
    previous = fileio.read_text(root, "_brain/privacy.yaml")
    dial.save(root, dial.Dial(mode="focus"))
    assert accept(root, data).status is queue.ProposalStatus.STALE
    assert fileio.read_text(root, "_brain/privacy.yaml") == previous
    assert dial.load(root).mode == "focus"


def test_batch_approval_confirms_onboarding_settings(root):
    (root / "_brain/manifest.json").write_text('{"version":1}')
    data = ai(
        root,
        "configuration propose",
        choices={
            "dial": {"mode": "focus"},
            "privacy": {"profile": "strict"},
            "self": dict.fromkeys(FEATURES, False),
        },
        reason="Owner's onboarding choices",
    )
    assert choices.decisions(root) == {}
    assert accept(root, data).status is queue.ProposalStatus.APPLIED
    selected = choices.decisions(root)
    assert selected["file:_brain/dial.yaml"] == "confirmed"
    assert selected["file:_brain/privacy.yaml"] == "confirmed"
    assert selected["self setup:choices"] == "confirmed"
    assert "finished" not in selected


@pytest.mark.parametrize(
    "choices",
    [
        {"dial": {"mode": "invented"}},
        {"self": {"mirror": "yes"}},
        {"privacy": {"profile": "hidden"}},
        {"../../escape": {"x": 1}},
        {"delegation": {"areas": {"work": {"create": 7}}}},
        {"history": {"allow_ai_commit": 1}},
    ],
)
def test_invalid_configuration_never_creates_proposals(root, choices):
    result = dispatch(
        Session(root, "ai:test"),
        "configuration propose",
        {"choices": choices, "reason": "Invalid choices"},
    )
    assert not result["ok"]
    assert queue.list_proposals(root) == []


def test_constitution_and_roles_can_be_proposed_but_other_agency_stays_owner_only(root):
    for content in (
        {"type": "constitution", "title": "Rules", "red_lines": ["Ask before sending"]},
        {
            "type": "role",
            "title": "Helper",
            "charter": "Help with plans",
            "allowed_ops": ["create"],
        },
    ):
        data = ai(root, "write", content=content)
        assert data["proposal_id"] and not data["written"]
        assert accept(root, data).status is queue.ProposalStatus.APPLIED
    bad = dispatch(
        Session(root, "ai:test"),
        "write",
        {"content": {"type": "view", "title": "Unapproved sharing", "allowed_types": ["note"]}},
    )
    assert not bad["ok"]


def test_review_is_scoped_and_approval_tools_remain_owner_only(root):
    data = ai(root, "dial set", mode="focus")
    assert ai(root, "review list")[0]["id"] == data["proposal_id"]
    assert ai(root, "review show", proposal_id=data["proposal_id"])["review"] == data["review"]
    assert dispatch(Session(root, "ai:other"), "review list", {})["data"] == []
    assert not dispatch(
        Session(root, "ai:other"), "review show", {"proposal_id": data["proposal_id"]}
    )["ok"]
    for name in ("onboarding_finish", "secret add"):
        assert (
            registry.engine_commands()[name].requires_confirmation
            or registry.engine_commands()[name].private_input
        )
    for name in (
        "dial set",
        "self setup",
        "onboarding_privacy",
        "delegation show",
        "delegation suggest",
    ):
        assert not needs_owner_terminal(name, {})


def test_shared_html_and_markdown_table_escape_content(root):
    data = ai(
        root,
        "configuration propose",
        choices={"dial": {"mode": "focus"}},
        reason="<script>alert(1)</script>",
    )
    from brain.write.review_format import html_table

    page = html_table(queue.get(root, data["proposal_id"]).review["rows"])
    assert "<table>" in page and "<th>Available options</th>" in page
    assert "<script>alert" not in page
    proposal = queue.get(root, data["proposal_id"])
    assert proposal.review["table_markdown"] in fileio.read_text(
        root, f"_brain/queue/{proposal.id}.md"
    )


def test_rejection_leaves_settings_unchanged(root):
    before = dial.load(root)
    data = ai(root, "dial set", mode="explore")
    queue.reject(root, data["proposal_id"], by="owner")
    assert dial.load(root) == before
    with pytest.raises(queue.ReviewError):
        accept(root, data)


def test_delegation_and_commit_permission_wait_for_review(root):
    data = ai(
        root,
        "configuration propose",
        choices={
            "delegation": {"areas": {"work": {"create": 5}}},
            "history": {"allow_ai_commit": True},
        },
        reason="Allow routine work",
    )
    assert not dispatch(Session(root, "ai:test"), "commit", {})["ok"]
    assert accept(root, data).status is queue.ProposalStatus.APPLIED
    assert ai(root, "delegation show")["areas"]["work"]["create"] == 5
    assert not dispatch(Session(root, "ai:test"), "commit", {"init": True})["ok"]


def test_undo_is_an_exact_reviewed_reversal(root):
    created = ai(root, "write", content={"type": "note", "title": "Example", "body": "Before"})
    edited = dispatch(
        Session(root, "ai:test"),
        "update_section",
        {"ref": created["path"], "heading": "Notes", "text": "After"},
    )
    assert edited["ok"], edited
    original = changelog.find_change(root, edited["change_id"])
    data = ai(root, "undo", change_id=original.id)
    assert fileio.read_text(root, created["path"]) == original.files[0].after
    assert accept(root, data).status is queue.ProposalStatus.APPLIED
    assert fileio.read_text(root, created["path"]) == original.files[0].before


def test_client_addition_is_reviewed_without_exposing_other_settings(root, tmp_path, monkeypatch):
    target = tmp_path / "client/config.json"
    target.parent.mkdir()
    target.write_text('{"privateToken":"never-show-this"}')
    monkeypatch.setattr(clients, "detected", lambda *_: {"claude-code": target})
    data = ai(root, "clients propose", client="claude-code")
    assert "never-show-this" not in json.dumps(data)
    assert "mcpServers" not in json.loads(target.read_text())
    assert accept(root, data).status is queue.ProposalStatus.APPLIED
    document = json.loads(target.read_text())
    assert document["privateToken"] == "never-show-this" and document["mcpServers"]


def test_client_change_after_preview_is_stale(root, tmp_path, monkeypatch):
    target = tmp_path / "config.json"
    target.write_text("{}")
    monkeypatch.setattr(clients, "detected", lambda *_: {"claude-code": target})
    data = ai(root, "clients propose", client="claude-code")
    target.write_text('{"ownerEdit":true}')
    assert accept(root, data).status is queue.ProposalStatus.STALE
    assert json.loads(target.read_text()) == {"ownerEdit": True}


def test_large_reviews_are_never_silently_truncated(root):
    result = dispatch(
        Session(root, "ai:test"),
        "configuration propose",
        {
            "choices": {"self": dict.fromkeys(FEATURES, True)},
            "reason": "Owner choices",
            "max_bytes": 1024,
        },
    )
    assert result["ok"] and result["warnings"][0]["code"] == "review-page"
    assert "next_offset" in result["data"]
    assert result["data"]["review_complete"] is False
    assert len(queue.list_proposals(root)) == 1
    fetched = ai(root, "review show", proposal_id=result["data"]["proposal_id"], max_bytes=256000)
    assert len(fetched["review"]["rows"]) == len(FEATURES)


def test_approval_rechecks_constitution_and_does_not_apply_blocked_settings(root):
    data = ai(root, "dial set", mode="focus")
    content = {
        "type": "constitution",
        "title": "Rules",
        "red_lines": ["Restrict settings"],
        "policy_rules": {
            "settings": {"clause": "No configuration changes", "operation": "configuration"}
        },
    }
    owner = dispatch(Session(root, "owner"), "write", {"content": content})
    assert owner["ok"], owner
    assert accept(root, data).status is queue.ProposalStatus.STALE
    assert dial.load(root).mode == "balanced"


def test_commit_permission_allows_only_local_checkpoint(root, monkeypatch):
    from brain.history import gitbatch

    called = []

    def checkpoint(*args, **kwargs):
        called.append(kwargs)
        return gitbatch.CommitResult(status="nothing-to-commit")

    monkeypatch.setattr(gitbatch, "commit", checkpoint)
    data = ai(
        root,
        "configuration propose",
        choices={"history": {"allow_ai_commit": True}},
        reason="Allow explicit local checkpoints",
    )
    assert accept(root, data).status is queue.ProposalStatus.APPLIED
    ai(root, "commit", reason="Checkpoint")
    assert called == [{"by": "ai:test", "reason": "Checkpoint", "init": False}]


def test_client_rolls_back_if_vault_commit_fails(root, tmp_path, monkeypatch):
    target = tmp_path / "client.json"
    target.write_text("{}")
    monkeypatch.setattr(clients, "detected", lambda *_: {"claude-code": target})
    data = ai(root, "clients propose", client="claude-code")

    def fail(*args, **kwargs):
        raise OSError("Simulated write failure")

    monkeypatch.setattr(approval.decide, "apply_changes", fail)
    assert accept(root, data).status is queue.ProposalStatus.STALE
    assert target.read_text() == "{}"


def test_cli_settings_request_without_owner_terminal_is_a_proposal(root, monkeypatch, capsys):
    from brain.onboarding.setup import local as installation

    monkeypatch.setattr(installation, "bound_vault", lambda: root)
    monkeypatch.setattr(terminal, "interactive", lambda: False)
    assert cli.main(["dial", "set", "--mode", "focus"]) == 0
    data = json.loads(capsys.readouterr().out)["data"]
    assert queue.get(root, data["proposal_id"]).by == "ai:local-shell"
    assert dial.load(root).mode == "balanced"


def test_shipped_configuration_workflows_validate(root):
    from brain.features.skills.commands import tools
    from brain.skills import registry

    types = Session(root, "ai:test").registry
    for name in ("setup", "dial"):
        checked = registry.check(root / "_brain/skills" / name, types, tools())
        assert checked.ok, checked.problems


def test_configuration_decision_is_applied_in_chat(root):
    from brain.agency.permissions import digest

    data = ai(root, "dial set", mode="focus")
    proposal = queue.get(root, data["proposal_id"])
    result = dispatch(
        Session(root, "ai:test"),
        "review confirm",
        {
            "proposal_id": proposal.id,
            "expected_digest": digest(proposal.files),
            "confirmation": "yes",
        },
    )
    assert result["ok"], result
    assert queue.get(root, proposal.id).status is queue.ProposalStatus.APPLIED


def test_authority_edits_are_reviewed_and_invalid_rules_are_refused(root):
    data = ai(
        root, "write", content={"type": "constitution", "title": "Rules", "red_lines": ["Ask"]}
    )
    accept(root, data)
    changed = ai(
        root,
        "update_field",
        ref=data["path"],
        name="red_lines",
        value=["Always ask before sending"],
    )
    assert changed["proposal_id"]
    assert accept(root, changed).status is queue.ProposalStatus.APPLIED
    invalid = dispatch(
        Session(root, "ai:test"),
        "update_field",
        {"ref": data["path"], "name": "policy_rules", "value": {"broken": {"operation": "create"}}},
    )
    assert not invalid["ok"]


@pytest.mark.parametrize("client", ["codex", "opencode", "claude-desktop"])
def test_other_client_formats_use_the_same_review_flow(root, tmp_path, monkeypatch, client):
    import tomllib

    target = tmp_path / ("config.toml" if client == "codex" else "config.json")
    before = (
        'privateToken = "keep-private"' if client == "codex" else '{"privateToken":"keep-private"}'
    )
    target.write_text(before)
    monkeypatch.setattr(clients, "detected", lambda *_: {client: target})
    data = ai(root, "clients propose", client=client)
    assert "keep-private" not in json.dumps(data)
    assert accept(root, data).status is queue.ProposalStatus.APPLIED
    document = (
        tomllib.loads(target.read_text()) if client == "codex" else json.loads(target.read_text())
    )
    assert document["privateToken"] == "keep-private"
    assert document[{"codex": "mcp_servers", "opencode": "mcp"}.get(client, "mcpServers")]


def test_runtime_guidance_reaches_existing_clients(root, monkeypatch):
    monkeypatch.setattr(gate, "status", lambda *_, **__: {"ready": False, "stage": "onboarding"})
    data = ai(root, "onboarding")
    assert data["configuration_review"]["version"] == 1
    assert data["configuration_review"]["propose_command"] == "configuration propose"
