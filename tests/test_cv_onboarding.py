"""CV onboarding and destructive reset use only disposable test vaults."""

import json
import shutil

import pytest

from brain.agency import dial, presets
from brain.app.bus import dispatch
from brain.app.session import Session
from brain.entrypoints.cli import main as cli
from brain.entrypoints.cli.parser import Parser
from brain.history.changelog import apply_changes
from brain.index.store import Index
from brain.kernel.io import fileio
from brain.onboarding import checklist, choices, cv, gate, vault
from brain.onboarding.setup import binding, discovery, guides
from brain.onboarding.setup import env as setup_env
from brain.onboarding.setup import local as installation
from brain.onboarding.setup.env import Env
from brain.orchestration import approval
from brain.secrets import terminal
from brain.write import queue


@pytest.fixture
def root(tmp_path, monkeypatch):
    target = tmp_path / "test-vault"
    shutil.copytree(vault.TEMPLATE_ROOT, target)
    monkeypatch.setattr(gate, "check", lambda *_, **__: None)
    monkeypatch.setattr(gate, "status", lambda *_, **__: {"ready": False, "stage": "onboarding"})
    return target


def careful(root):
    """CV imports follow the autonomy preset; under Careful an AI's import waits for review."""
    apply_changes(root, op="test", by="owner", files=presets.changes(root, "careful"), consent=None)
    return root


def send(root, decision="provided", **kwargs):
    return dispatch(Session(root, "ai:test"), "onboarding_cv", {"decision": decision, **kwargs})


def supplied():
    return {
        "source_name": "Example CV.txt",
        "source_text": "Example Person\nBS Mathematics, Example University, 2025.\nPython and SQL.",
        "records": [
            {"type": "profile", "title": "My profile", "name": "Example Person"},
            {
                "type": "note",
                "title": "Education",
                "tags": ["background"],
                "body": "BS Mathematics, Example University, 2025.",
            },
        ],
        "excerpts": ["Example Person", "BS Mathematics, Example University, 2025."],
    }


def test_cv_is_the_first_question_and_can_be_explicitly_skipped(root):
    progress = checklist.progress(Index(root), Session(root, "ai:test").registry)
    assert progress["next"][0]["id"] == cv.ITEM
    assert "CV" in progress["next"][0]["what"]
    assert progress["cv"]["decision"] == "requested"
    answer = send(root, decision="declined")
    assert answer["ok"], answer
    assert (
        checklist.progress(Index(root), Session(root, "ai:test").registry)["next"][0]["id"]
        == "profile:name"
    )
    assert cv.status(root)["decision"] == "declined"
    assert queue.list_proposals(root) == []


def test_cv_facts_apply_directly_when_hands_off(root):
    result = send(root, **supplied())
    assert result["ok"] and result["data"]["applied"], result
    assert cv.status(root)["decision"] == "provided"
    assert list((root / "01 Me").glob("*.md")), "the profile was saved"
    assert queue.list_proposals(root) == []


def test_cv_facts_wait_for_review_then_replace_answered_questions(root):
    careful(root)
    result = send(root, **supplied())
    assert result["ok"], result
    data = result["data"]
    assert cv.status(root)["decision"] == "awaiting-review"
    assert not list((root / "01 Me").glob("*.md"))
    assert "CV evidence: Example Person" in data["review"]["table_markdown"]
    with pytest.raises(queue.ReviewError):
        approval.approve(Index(root), data["proposal_id"], by="ai:test")
    approved = approval.approve(Index(root), data["proposal_id"], by="owner")
    assert approved.status is queue.ProposalStatus.APPLIED
    progress = checklist.progress(Index(root), Session(root, "ai:test").registry)
    pending = {item["id"] for item in progress["pending"]}
    assert cv.ITEM not in pending and "profile:name" not in pending
    assert "note:tags:background" not in pending
    for key in (
        "profile:preferred_name",
        "profile:timezone",
        "value:statement",
        "aspiration:statement",
        "constitution:red_lines",
        "file:_brain/dial.yaml",
        "file:_brain/privacy.yaml",
        "self setup:choices",
    ):
        assert key in pending
    assert cv.status(root)["source_name"] == "Example CV.txt"
    assert dial.load(root).mode == "balanced"
    assert supplied()["source_text"] not in fileio.read_text(root, cv.STATE)


def test_pending_cv_is_resumed_without_duplicate_imports(root):
    careful(root)
    first = send(root, **supplied())
    second = send(root, **supplied())
    assert second["data"]["already_pending"]
    assert second["data"]["proposal_id"] == first["data"]["proposal_id"]
    assert len(queue.list_proposals(root)) == 1
    queue.reject(root, first["data"]["proposal_id"], by="owner")
    assert cv.status(root)["decision"] == "requested"


@pytest.mark.parametrize(
    "patch",
    [
        {"excerpts": ["Invented evidence", "BS Mathematics, Example University, 2025."]},
        {"excerpts": []},
        {"source_text": ""},
        {
            "records": [
                {"type": "constitution", "title": "Guessed rules", "red_lines": ["No rules"]}
            ],
            "excerpts": ["Example Person"],
        },
        {
            "records": [
                {"type": "profile", "title": "Profile", "name": "Example Person", "timezone": "UTC"}
            ],
            "excerpts": ["Example Person"],
        },
        {
            "records": [{"type": "note", "title": "Guessed boundaries", "tags": ["ai-boundaries"]}],
            "excerpts": ["Example Person"],
        },
    ],
)
def test_unreadable_unsupported_or_personal_choices_are_not_imported(root, patch):
    data = {**supplied(), **patch}
    result = send(root, **data)
    assert not result["ok"], result
    assert cv.status(root)["decision"] == "requested"
    assert queue.list_proposals(root) == []
    assert not list((root / "01 Me").glob("*.md"))


def test_legacy_finished_vault_does_not_require_a_new_cv(root):
    choices.save_decision(root, "finished", "confirmed")
    assert cv.status(root)["resolved"]
    assert cv.ITEM not in {
        item["id"]
        for item in checklist.progress(Index(root), Session(root, "ai:test").registry)["pending"]
    }


def test_reset_accepts_an_older_template_and_erases_only_the_test_vault(tmp_path):
    root = tmp_path / "disposable-vault"
    vault._write_tree(root, vault._template_files(vault.TEMPLATE_ROOT))
    # Simulate a valid template from an earlier release.
    manifest = json.loads((root / vault.MANIFEST).read_text())
    manifest["files"]["Home.md"] = "0" * 64
    (root / vault.MANIFEST).write_text(json.dumps(manifest))
    for path, value in {
        "06 Notes/Personal.md": "personal test data",
        "Attachments/cv.txt": "test CV",
        cv.STATE: '{"decision":"provided"}',
        "_brain/secrets/master.json": "old test key",
        "_brain/onboarding/decisions.json": '{"finished":"confirmed"}',
        ".git/test-history": "old test history",
    }.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value)
    outside = tmp_path / "keep.txt"
    outside.write_text("Keep this external file")
    before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    _, plan = vault.reset_plan(root, vault.TEMPLATE_ROOT)
    assert plan["vault"] == str(root.resolve())
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    vault.reset(root, vault.TEMPLATE_ROOT, plan["inventory"])
    assert outside.read_text() == "Keep this external file"
    assert not (root / "06 Notes/Personal.md").exists()
    assert not (root / cv.STATE).exists() and not (root / "_brain/secrets/master.json").exists()
    assert not (root / ".git").exists()
    assert (root / "Home.md").is_file()
    assert "CV" in (root / "_brain/onboarding/recipe.md").read_text()


def test_reset_refuses_changes_after_preview(tmp_path):
    root = tmp_path / "disposable-vault"
    vault._write_tree(root, vault._template_files(vault.TEMPLATE_ROOT))
    _, plan = vault.reset_plan(root, vault.TEMPLATE_ROOT)
    (root / "New.md").write_text("Added after preview")
    with pytest.raises(ValueError, match="changed after preview"):
        vault.reset(root, vault.TEMPLATE_ROOT, plan["inventory"])
    assert (root / "New.md").read_text() == "Added after preview"


@pytest.mark.parametrize("backup", [None, "external-backup.enc"])
@pytest.mark.parametrize("mode", ["friendly", "json", "dry-run"])
def test_reset_completion_output(tmp_path, monkeypatch, capsys, backup, mode):
    root = tmp_path / "disposable-vault"
    vault._write_tree(root, vault._template_files(vault.TEMPLATE_ROOT))
    monkeypatch.setattr(installation, "bound_vault", lambda: root)
    monkeypatch.setattr(installation, "config_path", lambda: tmp_path / "local/install.json")
    monkeypatch.setattr(terminal, "interactive", lambda: True)
    monkeypatch.setattr(vault, "default_backup", lambda *_: tmp_path / backup)
    monkeypatch.setattr(vault, "backup", lambda *a: None)
    monkeypatch.setattr(terminal, "prompt", lambda *a, **kw: "test-password")
    answers = iter(["y" if backup else "n", root.name])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    args = ["reset", "vault"]
    if mode == "json":
        args.insert(0, "--json")
    elif mode == "dry-run":
        args.append("--dry-run")
    assert cli.main(args) == 0
    output = capsys.readouterr().out
    if mode == "friendly":
        assert "Completed: vault." in output
        assert "uv run unibrain setup_status" in output
        assert "set up again" in output
        assert '"ok"' not in output
        if backup:
            assert f"Verified encrypted backup saved to: {tmp_path / backup}" in output
        else:
            assert "Completed: vault." in output
    else:
        # Interactive JSON mode still includes the preview before the final envelope.
        start = output.rfind('{"ok":') if mode == "json" else 0
        result = json.loads(output[start:])
        assert result["ok"]
        assert "UniBrain has been reset successfully." not in output
        assert ("completed" in result["data"]) == (mode == "json")


def test_reset_vault_can_restart_private_setup(tmp_path, monkeypatch, capsys):
    root = tmp_path / "reset-vault"
    vault._write_tree(root, vault._template_files(vault.TEMPLATE_ROOT))
    monkeypatch.setattr(installation, "config_path", lambda: tmp_path / "local/install.json")
    monkeypatch.setattr(discovery, "obsidian_app", lambda *_: "installed")
    monkeypatch.setattr(discovery, "discover_obsidian", lambda *_: "installed")
    monkeypatch.setattr(guides, "provision", lambda *_: None)
    binding.bind(Env.current(), root)
    monkeypatch.setattr(terminal, "interactive", lambda: True)
    monkeypatch.setattr(terminal, "prompt", lambda *a, **kw: "test-password")
    monkeypatch.setattr(setup_env, "open_url", lambda *_: None)
    answers = iter(["Example Owner", "Y"])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    assert cli.main(["setup"]) == 0
    assert (root / "_brain/secrets/master.json").is_file()
    assert json.loads((root / "_brain/owner.json").read_text())["name"] == "Example Owner"
    state = gate.status(root, index=None)
    assert state["stage"] == "onboarding"
    assert state["next"][0]["id"] == cv.ITEM
    assert "From this point onwards, use AI" in capsys.readouterr().out


def test_cli_accepts_json_cv_records_and_excerpts():
    args = Parser().parse_args(
        [
            "onboarding_cv",
            "provided",
            "--records",
            '[{"type":"profile","title":"Profile","name":"Example"}]',
            "--excerpts",
            '["Example"]',
        ]
    )
    assert args.records[0]["name"] == "Example"
    assert args.excerpts == ["Example"]


def test_cv_pending_review_does_not_leak_between_clients(root):
    careful(root)
    assert send(root, **supplied())["ok"]
    other = dispatch(Session(root, "ai:other"), "onboarding_cv", {"decision": "provided"})
    assert not other["ok"]
    assert "Example Person" not in json.dumps(other)
