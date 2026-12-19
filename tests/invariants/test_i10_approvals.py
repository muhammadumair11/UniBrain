"""I-10: an approval binds the exact changes the owner saw. A proposal changed after review, a
wrong or stale digest, an expired proposal, or a vault changed meanwhile is refused and writes
nothing; a valid confirmation applies once."""

import dataclasses
import datetime as dt
import itertools

from hypothesis import given
from hypothesis import strategies as st
from strategies import TEXT

from brain.agency import permissions
from brain.app.bus import dispatch
from brain.write import queue

_titles = (f"Approval {n}" for n in itertools.count())


def _draft(session) -> tuple[queue.Proposal, str]:
    title = next(_titles)
    result = dispatch(
        session, "write", {"content": {"type": "note", "title": title}, "draft": True}
    )
    assert result["ok"], result
    return queue.get(session.root, result["data"]["proposal_id"]), title


def _confirm(session, proposal_id: str, digest: str) -> dict:
    return dispatch(
        session,
        "review confirm",
        {"proposal_id": proposal_id, "expected_digest": digest, "confirmation": "yes, save it"},
    )


def _written(session, title: str) -> bool:
    return (session.root / "06 Notes" / f"{title}.md").exists()


@given(TEXT)
def test_changed_after_review_is_refused(session, extra: str) -> None:
    proposal, title = _draft(session)
    seen = permissions.digest(proposal.files)
    changed = [
        dataclasses.replace(f, after=(f.after or "") + extra + "\nmore") for f in proposal.files
    ]
    proposal.files = changed
    queue._save(session.root, proposal, new=False)
    assert not _confirm(session, proposal.id, seen)["ok"]
    assert not _written(session, title)


@given(st.text("0123456789abcdef", min_size=64, max_size=64))
def test_a_wrong_digest_is_refused(session, digest: str) -> None:
    proposal, title = _draft(session)
    if digest == permissions.digest(proposal.files):
        return
    assert not _confirm(session, proposal.id, digest)["ok"]
    assert not _written(session, title)


def test_an_expired_proposal_is_refused(session) -> None:
    proposal, title = _draft(session)
    past = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)
    proposal.details["approval_route"]["expires_at"] = past.isoformat()
    queue._save(session.root, proposal, new=False)
    assert not _confirm(session, proposal.id, permissions.digest(proposal.files))["ok"]
    assert not _written(session, title)
    assert queue.get(session.root, proposal.id).status is queue.ProposalStatus.EXPIRED


def test_a_vault_changed_meanwhile_is_refused(session) -> None:
    proposal, title = _draft(session)
    target = session.root / "06 Notes" / f"{title}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("The owner wrote this first.\n", encoding="utf-8")
    assert not _confirm(session, proposal.id, permissions.digest(proposal.files))["ok"]
    assert target.read_text(encoding="utf-8") == "The owner wrote this first.\n"


def test_a_valid_confirmation_applies_exactly_once(session) -> None:
    proposal, title = _draft(session)
    digest = permissions.digest(proposal.files)
    assert _confirm(session, proposal.id, digest)["ok"]
    assert _written(session, title)
    assert not _confirm(session, proposal.id, digest)["ok"]
