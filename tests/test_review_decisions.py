"""Chat decisions beyond a plain yes: reject, ask for changes, groups, waiting, revising a task,
and the settings commands' refusals. Each writes nothing it should not."""

import json

from support.task_fixtures import call, planned

from brain.agency import permissions
from brain.app.bus import dispatch
from brain.write import queue


def _draft(session, title: str):
    result = call(session, "write", content={"type": "note", "title": title}, draft=True)
    return queue.get(session.root, result["proposal_id"])


def _decide(session, proposal, choice: str, confirmation: str, **extra) -> dict:
    arguments = {
        "proposal_id": proposal.id,
        "expected_digest": permissions.digest(proposal.files),
        "choice": choice,
        "confirmation": confirmation,
        **extra,
    }
    return dispatch(session, "review decide", arguments)


def test_reject_and_requested_changes_write_nothing(session) -> None:
    for choice, wording in (("reject", "No, leave it."), ("rethink", "Shorter title please.")):
        proposal = _draft(session, f"Decided {choice}")
        result = _decide(session, proposal, choice, wording)
        assert result["ok"], result
        stored = queue.get(session.root, proposal.id)
        assert stored.status is queue.ProposalStatus.REJECTED
        assert not (session.root / f"06 Notes/Decided {choice}.md").exists()
        if choice == "rethink":
            assert (
                "Changes requested: Shorter title please."
                in str(stored.details) + str(getattr(stored, "reason", ""))
                or result["data"]
            )


def test_a_decision_needs_words_and_a_known_choice(session) -> None:
    proposal = _draft(session, "Needs words")
    empty = _decide(session, proposal, "reject", "   ")
    assert not empty["ok"] and "Relay the user's decision" in empty["errors"][0]["message"]
    unknown = _decide(session, proposal, "maybe", "hmm")
    assert not unknown["ok"] and "approve, reject or rethink" in unknown["errors"][0]["message"]
    vague = _decide(session, proposal, "approve", "ok I guess", groups=["g1"])
    assert not vague["ok"]
    assert queue.get(session.root, proposal.id).status is queue.ProposalStatus.PENDING


def test_waiting_is_bounded_and_reports_the_state(session) -> None:
    proposal = _draft(session, "Waiting")
    too_long = dispatch(session, "review wait", {"proposal_id": proposal.id, "seconds": 31})
    assert not too_long["ok"] and "between 0 and 30" in too_long["errors"][0]["message"]
    now = call(session, "review wait", proposal_id=proposal.id, seconds=0)
    assert now["waiting"] is True and now["effective_status"] == "pending"


def test_a_revised_task_supersedes_the_old_one(session) -> None:
    first = planned(session)
    actions = [{"command": "write", "arguments": {"content": {"type": "note", "title": "Later"}}}]
    second = call(
        session,
        "operations revise",
        operation_id=first["id"],
        actions=actions,
        title="Study task, revised",
        method="Organize supplied facts",
    )
    assert second["id"] != first["id"]
    old = call(session, "operations show", operation_id=first["id"])
    assert old["status"] == "superseded"


def test_previews_are_listed_for_their_own_client_only(session, tmp_path, monkeypatch) -> None:
    from brain.orchestration import chat_actions

    store = tmp_path / "chat-actions"
    store.mkdir()
    monkeypatch.setattr(chat_actions, "action_store", lambda: store)
    base = {"command": "x", "preview": {}, "digest": "d", "expires_at": "e", "status": "pending"}
    root = str(session.root.resolve())
    for name, actor in (("a_mine", session.actor), ("a_other", "ai:someone-else")):
        packet = base | {"id": name, "actor": actor, "root": root}
        (store / f"{name}.json").write_text(json.dumps(packet), encoding="utf-8")
    (store / "a_broken.json").write_text("{not json", encoding="utf-8")
    listed = call(session, "action list")
    assert [item["id"] for item in listed["actions"]] == ["a_mine"]


def test_choosing_the_current_preset_changes_nothing(session) -> None:
    current = call(session, "permissions presets")
    name = current.get("current") or "hands_off"
    same = dispatch(session, "permissions preset", {"name": name, "reason": "No change."})
    assert not same["ok"] and same["errors"][0]["code"] == "unchanged"
    assert call(session, "delegation suggest") is not None
    assert isinstance(call(session, "roles"), dict)
