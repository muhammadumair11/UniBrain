"""Group selection uses visible IDs, with an independent review of the remainder."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from support.task_fixtures import call

from brain.app.bus import dispatch
from brain.app.session import Session
from brain.features.documents.editions import recover_documents
from brain.history import asset_journal, changelog
from brain.kernel.notes.health import health_entry
from brain.onboarding import gate
from brain.orchestration.approval import decide, groups
from brain.write import queue


@pytest.mark.parametrize("mood", ["happy", "calm", "fine", "neutral"])
def test_ordinary_mood_is_not_a_symptom(mood):
    fields = {"type": "journal", "mood": mood}
    assert not health_entry(fields, "Buy milk.")
    assert health_entry(fields, "Slept badly, feeling low.")
    assert health_entry({**fields, "tags": ["health/sleep"]}, "Buy milk.")
    assert health_entry({**fields, "mood": "anxious"}, "Buy milk.")


def _batch(session):
    for name, body in (("Alpha", "A"), ("Beta", "B"), ("Gamma", "[[Beta]]")):
        call(session, "write", content={"type": "note", "title": name, "body": body})
    definition = session.root / "_brain/types/note.yaml"
    raw = definition.read_text(encoding="utf-8").replace("version: 1", "version: 2", 1)
    definition.write_text(raw + "\nmigrations:\n  - {from: 1, to: 2}\n", encoding="utf-8")
    return call(session, "migrate versions", type_name="note", propose=True)


def test_migration_groups_are_visible_and_indivisible(session):
    data = _batch(session)
    groups = data["review"]["groups"]
    assert sorted(len(group["paths"]) for group in groups) == [1, 2]
    assert {r["group_id"] for r in data["review"]["rows"]} == {g["id"] for g in groups}
    selected = next(group for group in groups if len(group["paths"]) == 1)
    args = {
        "proposal_id": data["proposal_id"],
        "expected_digest": data["review"]["approval"]["digest"],
        "choice": "approve",
        "confirmation": "yes",
    }
    for invalid in ([], [selected["paths"][0]], [selected["id"]] * 2):
        assert not dispatch(session, "review decide", {**args, "groups": invalid})["ok"]
    result = call(session, "review decide", **args, groups=[selected["id"]])
    assert [item["status"] for item in result] == ["applied", "pending"]
    replay = dispatch(session, "review decide", {**args, "groups": [selected["id"]]})
    assert not replay["ok"] and replay["change_id"] is None
    assert replay["errors"][0]["code"] == "already-applied"
    assert replay["data"][0]["change_id"] == result[0]["change_id"]
    pending = queue.get(session.root, result[1]["id"])
    assert len(pending.files) == 2
    assert all(
        (session.root / file.path).read_bytes() == file.before.encode() for file in pending.files
    )
    confirm = {
        "proposal_id": pending.id,
        "expected_digest": pending.review["approval"]["digest"],
        "confirmation": "yes",
    }
    assert not dispatch(session, "review confirm", confirm)["ok"]
    call(session, "review show", proposal_id=pending.id)
    assert call(session, "review confirm", **confirm)["applied"]


def test_committed_migration_reconciles_after_queue_failure(session, monkeypatch):
    data = _batch(session)
    identifier = data["proposal_id"]
    args = {
        "proposal_id": identifier,
        "expected_digest": data["review"]["approval"]["digest"],
        "confirmation": "yes",
    }

    def interrupt(*args, **kwargs):
        raise OSError("Unable to publish the queue receipt.")

    with monkeypatch.context() as patch:
        patch.setattr(decide, "_save", interrupt)
        assert not dispatch(session, "review confirm", args)["ok"]
    assert asset_journal.pending(session.root)
    assert queue.get(session.root, identifier).status is queue.ProposalStatus.PENDING
    result = recover_documents(session)
    proposal = queue.get(session.root, identifier)
    assert proposal.status is queue.ProposalStatus.APPLIED
    assert result["data"]["transactions"] == [
        {"status": "completed", "change_id": proposal.change_id}
    ]
    assert recover_documents(session)["data"]["transactions"] == []
    assert not dispatch(session, "review confirm", args)["ok"]
    receipts = [
        c.id for c in changelog.read_log(session.root) if c.details.get("proposal") == identifier
    ]
    assert receipts == [proposal.change_id]
    assert all((session.root / f.path).read_bytes() == f.after.encode() for f in proposal.files)


def _interrupt(session, command, args):
    fixture = session.root.parent / "review-worker.json"
    fixture.write_text(json.dumps([session.permission_session, command, args]), encoding="utf-8")
    launcher = Path(__file__).parent / "scenarios" / "_launch.py"
    run = subprocess.run(
        [sys.executable, str(launcher), __file__, str(fixture)],
        capture_output=True,
        timeout=90,
        check=False,
    )
    assert run.returncode == 73, (run.stdout, run.stderr)


def _worker(fixture):
    if fixture.name != "review-worker.json" or not fixture.is_file():
        raise ValueError("A disposable review fixture is required.")
    token, command, args = json.loads(fixture.read_text(encoding="utf-8"))
    root = fixture.parent / "vault"
    gate.check = lambda *_, **__: None
    gate.status = lambda *_, **__: {"ready": True, "stage": "ready"}
    session = Session(root, "ai:tasks", persistent=True, permission_session=token)

    def before_receipt(folder, proposal, **kwargs):
        assert proposal.status is queue.ProposalStatus.APPLIED and proposal.change_id
        os._exit(73)

    def after_split(index, identifier, **kwargs):
        parent = queue.get(root, args["proposal_id"])
        assert parent.status is queue.ProposalStatus.SUPERSEDED
        assert identifier == parent.details["selected_child"]
        os._exit(73)

    if command == "review confirm":
        decide._save = before_receipt
    elif command == "review decide":
        groups.approve = after_split
    else:
        raise ValueError(command)
    raise AssertionError(dispatch(session, command, args))


def test_process_loss_before_queue_receipt(session):
    data = _batch(session)
    identifier = data["proposal_id"]
    args = {
        "proposal_id": identifier,
        "expected_digest": data["review"]["approval"]["digest"],
        "confirmation": "yes",
    }
    root = session.root
    _interrupt(session, "review confirm", args)
    assert asset_journal.pending(root)
    assert queue.get(root, identifier).status is queue.ProposalStatus.PENDING
    receipts = [c.id for c in changelog.read_log(root) if c.details.get("proposal") == identifier]
    assert len(receipts) == 1
    assert recover_documents(session)["data"]["transactions"] == [
        {"status": "completed", "change_id": receipts[0]}
    ]
    assert recover_documents(session)["data"]["transactions"] == []
    assert not asset_journal.pending(root)
    saved = queue.get(root, identifier)
    assert saved.status is queue.ProposalStatus.APPLIED and saved.change_id == receipts[0]
    assert not dispatch(session, "review confirm", args)["ok"]
    after = [c.id for c in changelog.read_log(root) if c.details.get("proposal") == identifier]
    assert after == receipts
    assert all((root / f.path).read_bytes() == f.after.encode() for f in saved.files)


def test_process_loss_after_group_split(session):
    data = _batch(session)
    selected, other = sorted(data["review"]["groups"], key=lambda g: len(g["paths"]))
    args = {
        "proposal_id": data["proposal_id"],
        "expected_digest": data["review"]["approval"]["digest"],
        "confirmation": "yes",
        "choice": "approve",
        "groups": [selected["id"]],
    }
    root = session.root
    _interrupt(session, "review decide", args)
    parent = queue.get(root, data["proposal_id"])
    children = parent.details["children"]
    assert all(queue.get(root, key).status is queue.ProposalStatus.PENDING for key in children)
    assert not dispatch(session, "review decide", {**args, "groups": [other["id"]]})["ok"]
    assert all((root / f.path).read_bytes() == f.before.encode() for f in parent.files)
    result = call(session, "review decide", **args)
    assert [item["id"] for item in result] == children
    assert [item["status"] for item in result] == ["applied", "pending"]
    replay = dispatch(session, "review decide", args)
    assert not replay["ok"] and replay["errors"][0]["code"] == "already-applied"
    changes = [c.id for c in changelog.read_log(root) if c.details.get("proposal") in children]
    assert changes == [result[0]["change_id"]]
    for file in parent.files:
        expected = file.after if file.path in selected["paths"] else file.before
        assert (root / file.path).read_bytes() == expected.encode()


if __name__ == "__main__":
    _worker(Path(sys.argv[1]))
