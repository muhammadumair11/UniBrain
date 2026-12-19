"""Proposals and permission settings in older formats never gain authority; they renew into
fresh chat proposals."""

import datetime as dt

from support.task_fixtures import call

from brain.agency import permissions
from brain.app.bus import dispatch
from brain.index.store import Index
from brain.orchestration import approval
from brain.write import queue


def test_previous_permission_format_and_proposals_do_not_gain_authority(session):
    result = call(session, "write", content={"type": "note", "title": "Legacy"}, draft=True)
    item = queue.get(session.root, result["proposal_id"])
    item.details.pop("approval_route")
    queue._save(session.root, item, new=False)
    cfg = call(
        session,
        "configuration propose",
        choices={"permissions": {"chat_types": ["note"]}},
        reason="Explicitly enable a new chat scope",
    )
    approval.approve(Index(session.root), cfg["proposal_id"], by="owner")
    explained = call(session, "permissions explain", proposal_id=item.id)
    assert explained["mode"] == "deny" and explained["next_action"] == "review renew"
    confirmed = dispatch(
        session,
        "review confirm",
        {
            "proposal_id": item.id,
            "expected_digest": permissions.digest(item.files),
            "confirmation": "yes",
        },
    )
    assert not confirmed["ok"] and "predates chat approval" in confirmed["errors"][0]["message"]
    assert not (session.root / "06 Notes/Legacy.md").exists()
    renewed = call(session, "review renew", proposal_id=item.id)
    fresh = queue.get(session.root, renewed["id"])
    assert fresh.details["approval_route"]["mode"] == "chat"


def test_expired_chat_can_be_renewed_but_previous_digest_target_does_not_apply(session):
    cfg = call(
        session,
        "configuration propose",
        choices={"permissions": {"chat_types": ["note"]}},
        reason="Enable explicit chat scope",
    )
    approval.approve(Index(session.root), cfg["proposal_id"], by="owner")
    result = call(session, "write", content={"type": "note", "title": "Renew"}, draft=True)
    item = queue.get(session.root, result["proposal_id"])
    item.details["approval_route"]["expires_at"] = (
        dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)
    ).isoformat()
    queue._save(session.root, item, new=False)
    expired = dispatch(
        session,
        "review confirm",
        {
            "proposal_id": item.id,
            "expected_digest": permissions.digest(item.files),
            "confirmation": "yes",
        },
    )
    assert not expired["ok"]
    assert queue.get(session.root, item.id).status is queue.ProposalStatus.EXPIRED
    renewed = call(session, "review renew", proposal_id=item.id)
    assert renewed["id"] != item.id
    assert not (session.root / "06 Notes/Renew.md").exists()


def test_legacy_owner_only_policy_loads_as_review(session):
    from brain.kernel.types import PolicyAction

    assert PolicyAction("owner_only") is PolicyAction.REVIEW
    assert set(PolicyAction) == {PolicyAction.APPLY, PolicyAction.REVIEW}


def test_pending_legacy_proposal_uses_chat_without_migration(session):
    original = call(
        session, "write", content={"type": "note", "title": "Existing pending"}, draft=True
    )
    proposal = queue.get(session.root, original["proposal_id"])
    proposal.details["approval_route"]["mode"] = "local"
    queue._save(session.root, proposal, new=False)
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
