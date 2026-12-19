"""Automatic and chat decisions across ordinary work, setup and maintenance."""

import pytest

from brain.agency import permissions
from brain.app import registry
from brain.app.bus import dispatch
from brain.app.session import Session
from brain.kernel import settings
from brain.kernel.io import fileio
from brain.onboarding import gate, vault
from brain.onboarding.setup import local as installation
from brain.write import queue


@pytest.fixture
def root(tmp_path, monkeypatch):
    target = tmp_path / "vault"
    vault._write_tree(target, vault._template_files(vault.TEMPLATE_ROOT))
    monkeypatch.setattr(gate, "check", lambda *_, **__: None)
    monkeypatch.setattr(gate, "status", lambda *_, **__: {"ready": False, "stage": "onboarding"})
    monkeypatch.setattr(installation, "bound_vault", lambda: target.resolve())
    monkeypatch.setattr(installation, "config_path", lambda: tmp_path / "installation.json")
    return target


def run(root, command, **args):
    return dispatch(Session(root, "ai:test"), command, args)


def cv_args():
    return {
        "decision": "provided",
        "source_name": "CV.txt",
        "source_text": "Example Person. Mathematics graduate.",
        "records": [{"type": "profile", "title": "Profile", "name": "Example Person"}],
        "excerpts": ["Example Person"],
    }


def test_only_two_modes_and_no_browser_commands(root):
    assert permissions.MODES == ("automatic", "chat")
    assert (
        not {"review open", "permissions open", "permissions service", "sync"}
        & registry.engine_commands().keys()
    )
    assert not hasattr(next(iter(registry.engine_commands().values())), "owner_only")
    assert not registry.engine_commands()["onboarding_finish"].private_input
    assert registry.engine_commands()["onboarding_finish"].requires_confirmation


def test_cv_facts_import_automatically_and_keep_evidence(root):
    result = run(root, "onboarding_cv", **cv_args())
    assert result["ok"], result
    assert result["data"]["applied"], result
    assert not queue.list_proposals(root)
    assert "CV evidence: Example Person" in fileio.read_text(root, "01 Me/Profile.md")
    assert run(root, "onboarding_cv", **cv_args())["data"]["already_resolved"]


def test_review_autonomy_asks_in_chat_for_cv(root):
    fileio.replace(root, "_brain/autonomy.yaml", "level: review\n")
    result = run(root, "onboarding_cv", **cv_args())
    assert result["ok"] and not result["data"]["applied"]
    proposal = queue.get(root, result["data"]["proposal_id"])
    assert proposal.details["approval_route"]["mode"] == "chat"
    confirmed = run(
        root,
        "review confirm",
        proposal_id=proposal.id,
        expected_digest=permissions.digest(proposal.files),
        confirmation="yes",
    )
    assert confirmed["ok"], confirmed
    assert queue.get(root, proposal.id).decided_by == "ai:test"


def test_autonomy_change_and_legacy_proposal_confirm_in_chat(root):
    result = run(
        root,
        "configuration propose",
        choices={"autonomy": {"level": "review"}},
        reason="Ask before ordinary model changes",
    )
    proposal = queue.get(root, result["data"]["proposal_id"])
    assert settings.autonomy(root) == "field"
    # Simulate a proposal left by a pre-migration installation.
    proposal.details["approval_route"]["mode"] = "local"
    queue._save(root, proposal, new=False)
    result = run(
        root,
        "review confirm",
        proposal_id=proposal.id,
        expected_digest=permissions.digest(proposal.files),
        confirmation="go ahead",
    )
    assert result["ok"], result
    assert settings.autonomy(root) == "review"


def test_changed_and_ambiguous_proposals_do_not_apply(root):
    result = run(
        root,
        "configuration propose",
        choices={"autonomy": {"level": "review"}},
        reason="Test choice",
    )
    proposal = queue.get(root, result["data"]["proposal_id"])
    for confirmation in ("maybe", "yes but only some", "no"):
        assert not run(
            root,
            "review confirm",
            proposal_id=proposal.id,
            expected_digest=permissions.digest(proposal.files),
            confirmation=confirmation,
        )["ok"]
    assert not run(
        root, "review confirm", proposal_id=proposal.id, expected_digest="wrong", confirmation="yes"
    )["ok"]
    assert settings.autonomy(root) == "field"


def test_consequential_command_needs_exact_chat_decision(root):
    result = run(root, "fix_ids")
    assert result["ok"], result
    action = result["data"]
    assert action["mode"] == "chat" and action["status"] == "pending"
    result = run(
        root,
        "action decide",
        action_id=action["id"],
        expected_digest=action["digest"],
        choice="approve",
        confirmation="yes",
    )
    assert result["ok"], result
    replay = run(
        root,
        "action decide",
        action_id=action["id"],
        expected_digest=action["digest"],
        choice="approve",
        confirmation="yes",
    )
    assert not replay["ok"]


def test_reset_rejection_keeps_files_and_changes_invalidate_preview(root):
    action = run(root, "maintenance plan", scope="cache")["data"]
    result = run(
        root,
        "action decide",
        action_id=action["id"],
        expected_digest=action["digest"],
        choice="reject",
        confirmation="Keep my data",
    )
    assert result["ok"] and not result["data"]["applied"]
    assert (root / vault.MANIFEST).exists()
    action = run(root, "maintenance plan", scope="content")["data"]
    fileio.write_new(root, "06 Notes/new.md", "New content after the preview")
    result = run(
        root,
        "action decide",
        action_id=action["id"],
        expected_digest=action["digest"],
        choice="approve",
        confirmation="yes",
    )
    assert not result["ok"]
    assert fileio.read_text(root, "06 Notes/new.md")


def test_full_reset_runs_from_chat_without_terminal_and_cannot_replay(root, monkeypatch):
    # D19: a full reset decided in chat also needs the owner's Confirm click in the private
    # window. Without it nothing is removed; with it (and "without backup") the reset runs.
    from dataclasses import replace

    from brain.onboarding.setup import env as setup_env

    current = setup_env.Env.current

    def click(answer):
        return classmethod(lambda cls: replace(current(), confirm=lambda *_: answer))

    monkeypatch.setattr(setup_env.Env, "current", click(False))
    declined = run(root, "maintenance plan", scope="vault")["data"]
    result = run(
        root,
        "action decide",
        action_id=declined["id"],
        expected_digest=declined["digest"],
        choice="approve",
        confirmation="yes, without backup",
    )
    assert result["ok"] and result["data"]["status"] == "cancelled", result
    assert (root / "_brain/secrets/master.json").exists() or (
        root / "_brain/manifest.json"
    ).exists()
    monkeypatch.setattr(setup_env.Env, "current", click(True))
    action = run(root, "maintenance plan", scope="vault")["data"]
    result = run(
        root,
        "action decide",
        action_id=action["id"],
        expected_digest=action["digest"],
        choice="approve",
        confirmation="yes, without backup",
    )
    assert result["ok"], result
    assert result["data"]["completed"] == "vault"
    assert not (root / "_brain/secrets/master.json").exists()
    assert not run(
        root,
        "action decide",
        action_id=action["id"],
        expected_digest=action["digest"],
        choice="approve",
        confirmation="yes, without backup",
    )["ok"]
