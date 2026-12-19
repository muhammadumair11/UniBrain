"""Complete permission workflows over disposable vaults and real command handlers."""

import datetime as dt
import json

import pytest
from support.task_fixtures import call, execute, planned

from brain.agency import permissions
from brain.app.bus import dispatch
from brain.index.store import Index
from brain.kernel.io import fileio
from brain.orchestration import approval, operations
from brain.write import queue


def test_plan_execute_resume_and_grouped_undo(session):
    plan = planned(session)
    assert not (session.root / "06 Notes/Study topic.md").exists()
    assert plan["actions"][1]["status"] == "blocked"
    done = execute(session, plan)
    assert done["status"] == "completed", done
    report = call(session, "operations report", operation_id=plan["id"])
    assert len(report["changes"]) == 2
    assert execute(session, plan)["status"] == "completed"
    assert len(call(session, "operations report", operation_id=plan["id"])["changes"]) == 2
    result = call(session, "operations undo", operation_id=plan["id"])
    proposal = queue.get(session.root, result["id"])
    assert len(proposal.files) == 1 and proposal.files[0].after is None
    assert (
        approval.approve(Index(session.root), proposal.id, by="owner").status
        is queue.ProposalStatus.APPLIED
    )
    assert not (session.root / "06 Notes/Study topic.md").exists()


def test_mixed_task_independent_work_and_owner_review(session):
    plan = planned(
        session,
        [
            {
                "id": "protected",
                "command": "write",
                "arguments": {
                    "content": {"type": "value", "title": "Honesty", "statement": "Honesty matters"}
                },
            },
            {
                "id": "ordinary",
                "command": "write",
                "arguments": {"content": {"type": "note", "title": "Independent"}},
            },
        ],
    )
    result = execute(session, plan)
    assert result["actions"][0]["status"] == "queued"
    assert result["actions"][1]["status"] == "applied"
    pending = queue.list_proposals(session.root)
    approval.approve(Index(session.root), pending[0].id, by="owner")
    assert call(session, "operations show", operation_id=plan["id"])["status"] == "completed"


def test_material_conflict_and_cancel_block_future_task_execution(session):
    call(session, "write", content={"type": "note", "title": "Existing"})
    plan = planned(
        session,
        [
            {
                "id": "edit",
                "command": "update_section",
                "arguments": {
                    "ref": "Existing",
                    "heading": "Notes",
                    "text": "First",
                    "create": True,
                },
            }
        ],
    )
    call(
        session, "update_section", ref="Existing", heading="Notes", text="Intervening", create=True
    )
    changed = execute(session, plan)
    assert changed["status"] == "needs_changes"
    assert "Intervening" in fileio.read_text(session.root, "06 Notes/Existing.md")
    call(session, "operations cancel", operation_id=plan["id"])
    assert not dispatch(
        session,
        "operations run",
        {"operation_id": plan["id"], "expected_digest": plan["manifest_digest"]},
    )["ok"]


@pytest.mark.parametrize(
    "actions",
    [
        [{"id": "a", "command": "write", "arguments": {}, "depends_on": ["missing"]}],
        [{"id": "a", "command": "write", "arguments": {}, "depends_on": ["a"]}],
        [{"command": "configuration propose", "arguments": {}}],
    ],
)
def test_bad_or_authority_actions_cannot_be_planned(session, actions):
    assert not dispatch(
        session, "operations plan", {"actions": actions, "title": "Bad task", "method": "Test"}
    )["ok"]


def test_owner_can_split_only_independent_groups(session):
    session.permission_draft = True
    batch = call(
        session,
        "capture",
        records=[
            {"type": "note", "title": "A"},
            {"type": "note", "title": "B"},
            {"type": "note", "title": "C", "body": "[[B]]"},
        ],
    )
    proposal = queue.get(session.root, batch["proposal_id"])
    groups = queue.groups(session.root, proposal)
    assert sorted(len(g["paths"]) for g in groups) == [1, 2]
    selected = next(g for g in groups if len(g["paths"]) == 1)
    children = approval.approve_groups(
        Index(session.root),
        proposal.id,
        [selected["id"]],
        by="owner",
        expected_digest=permissions.digest(proposal.files),
    )
    assert children[0].status is queue.ProposalStatus.APPLIED
    assert children[1].status is queue.ProposalStatus.PENDING
    assert fileio.read_text(session.root, selected["paths"][0]) is not None
    replay = approval.approve_groups(
        Index(session.root),
        proposal.id,
        [selected["id"]],
        by="owner",
        expected_digest=permissions.digest(proposal.files),
    )
    assert replay[0].change_id == children[0].change_id


def test_chat_permission_preview_then_pause_and_revoke(session):
    root = session.root
    grant = {
        "id": "test-chat-grant",
        "actor": session.actor,
        "kind": "standing",
        "types": ["note"],
        "operations": ["create"],
        "paths": ["06 Notes/"],
        "max_uses": 2,
        "max_files": 2,
        "expires_at": (dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)).isoformat(),
    }
    for grants in ([grant], [{**grant, "paused": True}], []):
        result = dispatch(
            session,
            "configuration propose",
            {"choices": {"permissions": {"grants": grants}}, "reason": "User's explicit limits"},
        )
        assert result["ok"], result
        proposal = queue.get(root, result["data"]["proposal_id"])
        result = dispatch(
            session,
            "review confirm",
            {
                "proposal_id": proposal.id,
                "expected_digest": permissions.digest(proposal.files),
                "confirmation": "yes",
            },
        )
        assert result["ok"], result
        assert permissions.load(root)["grants"] == grants


def test_task_manifest_scope_and_sample_method_are_bound(session):
    # A reviewed sample is separate from approving the future task method.
    sample = call(session, "write", content={"type": "note", "title": "Sample"}, draft=True)
    approved = approval.approve(Index(session.root), sample["proposal_id"], by="owner")
    plan = planned(
        session,
        [{"command": "write", "arguments": {"content": {"type": "note", "title": "Remainder"}}}],
        method="Summarize supplied facts",
    )
    grant = {
        "id": "sample-rule",
        "actor": session.actor,
        "kind": "task",
        "task_id": plan["id"],
        "operation_id": plan["id"],
        "types": ["note"],
        "operations": ["create"],
        "paths": ["06 Notes/"],
        "max_uses": 1,
        "max_files": 1,
        "expires_at": (dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)).isoformat(),
        "sample": {"change_id": approved.change_id, "method_digest": plan["method_digest"]},
    }
    cfg = call(
        session,
        "configuration propose",
        choices={"permissions": {"grants": [grant]}},
        reason="Approve the sample method for this remaining task",
    )
    approval.approve(Index(session.root), cfg["proposal_id"], by="owner")
    note_type = fileio.read_text(session.root, "_brain/types/note.yaml")
    fileio.replace(
        session.root, "_brain/types/note.yaml", note_type + "\npolicy: {create: review}\n"
    )
    fileio.replace(session.root, "_brain/autonomy.yaml", "level: review\n")
    session._types = None
    result = execute(session, plan)
    assert result["status"] == "completed", json.dumps(result)


def test_interruption_after_dependent_write_does_not_repeat_it(session, monkeypatch):
    plan = planned(session)
    original = operations._save
    failed = False

    def interrupted(root, value, actor, consent):
        nonlocal failed
        second = value["actions"][1]
        if not failed and any(p["status"] == "applied" for p in second.get("parts", [])):
            failed = True
            raise OSError("simulated interruption after target commit")
        return original(root, value, actor, consent)

    monkeypatch.setattr(operations.execute, "_save", interrupted)
    result = dispatch(
        session,
        "operations run",
        {"operation_id": plan["id"], "expected_digest": plan["manifest_digest"]},
    )
    assert not result["ok"] and failed
    monkeypatch.setattr(operations.execute, "_save", original)
    assert execute(session, plan)["status"] == "completed"
    assert len(call(session, "operations report", operation_id=plan["id"])["changes"]) == 2


def test_partial_task_batch_tracks_both_children_before_completion(session):
    plan = planned(
        session,
        [
            {
                "command": "capture",
                "arguments": {
                    "draft": True,
                    "records": [
                        {"type": "note", "title": "Separate A"},
                        {"type": "note", "title": "Separate B"},
                    ],
                },
            }
        ],
    )
    pending = execute(session, plan)
    proposal = queue.get(session.root, pending["actions"][0]["parts"][0]["proposal_id"])
    group = queue.groups(session.root, proposal)[0]
    children = approval.approve_groups(
        Index(session.root),
        proposal.id,
        [group["id"]],
        by="owner",
        expected_digest=permissions.digest(proposal.files),
    )
    assert call(session, "operations show", operation_id=plan["id"])["status"] != "completed"
    approval.approve(Index(session.root), children[1].id, by="owner")
    assert call(session, "operations show", operation_id=plan["id"])["status"] == "completed"


def test_committed_owner_approval_recovers_after_receipt_state_failure(session, monkeypatch):
    result = call(
        session, "write", content={"type": "note", "title": "Recover approval"}, draft=True
    )
    identifier = result["proposal_id"]
    original = queue._save

    def interrupted(root, item, *, new):
        if item.id == identifier and item.status is queue.ProposalStatus.APPLIED:
            raise OSError("simulated queue state interruption")
        return original(root, item, new=new)

    monkeypatch.setattr(approval.decide, "_save", interrupted)
    with pytest.raises(OSError):
        approval.approve(Index(session.root), identifier, by="owner")
    monkeypatch.setattr(approval.decide, "_save", original)
    repaired = approval.approve(Index(session.root), identifier, by="owner")
    assert repaired.status is queue.ProposalStatus.APPLIED
    from brain.history.changelog import read_log

    assert sum(c.details.get("proposal") == identifier for c in read_log(session.root)) == 1


def test_cancelled_task_proposal_cannot_be_approved_later(session):
    plan = planned(
        session,
        [
            {
                "command": "write",
                "arguments": {"draft": True, "content": {"type": "note", "title": "Stopped"}},
            }
        ],
    )
    result = execute(session, plan)
    identifier = result["actions"][0]["parts"][0]["proposal_id"]
    call(session, "operations cancel", operation_id=plan["id"])
    with pytest.raises(queue.ReviewError):
        approval.approve(Index(session.root), identifier, by="owner")
    assert not (session.root / "06 Notes/Stopped.md").exists()


def test_one_command_batch_draft_and_wait_are_resumable(session):
    result = call(session, "capture", records=[{"type": "note", "title": "CLI batch"}], draft=True)
    waiting = call(session, "review wait", proposal_id=result["proposal_id"], seconds=0)
    assert waiting["waiting"]
    approval.approve(Index(session.root), result["proposal_id"], by="owner")
    assert (
        call(session, "review wait", proposal_id=result["proposal_id"], seconds=0)[
            "effective_status"
        ]
        == "applied"
    )


def test_type_protection_changed_after_planning_is_checked_before_commit(session):
    plan = planned(
        session,
        [
            {
                "command": "write",
                "arguments": {"content": {"type": "note", "title": "Now protected"}},
            }
        ],
    )
    before = fileio.read_text(session.root, "_brain/types/note.yaml")
    fileio.replace(session.root, "_brain/types/note.yaml", before + "\nseat: true\n")
    result = execute(session, plan)
    assert result["actions"][0]["status"] == "queued"
    assert not (session.root / "06 Notes/Now protected.md").exists()
    proposal = queue.get(session.root, result["actions"][0]["parts"][0]["proposal_id"])
    # Every proposal is decided in chat (D19); protected types are only kept out of grants.
    assert proposal.details["approval_route"]["mode"] == "chat"


def test_schema_change_cannot_apply_a_prepared_invalid_record(session):
    plan = planned(
        session,
        [
            {
                "command": "write",
                "arguments": {"content": {"type": "note", "title": "Schema change"}},
            }
        ],
    )
    before = fileio.read_text(session.root, "_brain/types/note.yaml")
    # A newly required field invalidates the prepared create under the latest schema.
    updated = before.replace(
        "fields:", "fields:\n  fresh_required: {kind: text, required: true}", 1
    )
    fileio.replace(session.root, "_brain/types/note.yaml", updated)
    result = execute(session, plan)
    assert result["status"] == "needs_changes"
    assert result["actions"][0]["parts"][0]["status"] == "denied"
    assert not (session.root / "06 Notes/Schema change.md").exists()
