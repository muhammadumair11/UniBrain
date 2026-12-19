"""Permission checks use disposable vaults, never local owner data."""

import datetime as dt
import json
import shutil

import pytest

from brain.agency import grant_schema, permissions
from brain.agency.rules.explain import route
from brain.app.bus import dispatch
from brain.app.session import Session
from brain.history import changelog
from brain.index.store import Index
from brain.kernel.io import fileio
from brain.onboarding import cv, gate, vault
from brain.orchestration import approval
from brain.write import queue


@pytest.fixture
def root(tmp_path, monkeypatch):
    target = tmp_path / "vault"
    shutil.copytree(vault.TEMPLATE_ROOT, target)
    monkeypatch.setattr(gate, "check", lambda *_, **__: None)
    monkeypatch.setattr(gate, "status", lambda *_, **__: {"ready": False, "stage": "onboarding"})
    fileio.replace(target, "_brain/autonomy.yaml", "level: review\n")
    return target


def send(root, command, **arguments):
    if command == "configuration propose":
        arguments.setdefault("reason", "Explicit test owner choices")
    return dispatch(Session(root, "ai:test"), command, arguments)


def enable(root):
    result = send(
        root,
        "configuration propose",
        choices={
            "permissions": {
                "version": 1,
                "chat_types": ["profile", "source", "note"],
                "expires_minutes": 30,
            }
        },
    )
    assert result["ok"], result
    proposal = result["data"]["proposal_id"]
    assert queue.get(root, proposal).details["approval_route"]["mode"] == "chat"
    approval.approve(Index(root), proposal, by="owner")


def intake(root):
    result = send(
        root,
        "onboarding_cv",
        decision="provided",
        source_name="CV.txt",
        source_text="Example Person. Mathematics graduate.",
        records=[{"type": "profile", "title": "Profile", "name": "Example Person"}],
        excerpts=["Example Person"],
    )
    assert result["ok"], result
    return queue.get(root, result["data"]["proposal_id"])


def confirm(root, proposal, **changes):
    return send(
        root,
        "review confirm",
        proposal_id=proposal.id,
        expected_digest=changes.get("digest", permissions.digest(proposal.files)),
        confirmation=changes.get("confirmation", "yes"),
    )


def test_legacy_defaults_and_pending_proposals_use_chat(root):
    proposal = intake(root)
    proposal.details["approval_route"]["mode"] = "local"
    queue._save(root, proposal, new=False)
    assert confirm(root, proposal)["ok"]
    assert cv.status(root)["resolved"]


def test_chat_cv_applies_exact_batch_without_owner_impersonation(root):
    enable(root)
    proposal = intake(root)
    route = send(root, "permissions explain", proposal_id=proposal.id)
    assert route["data"]["mode"] == "chat", proposal.details
    result = confirm(root, proposal)
    assert result["ok"], result
    assert cv.status(root)["decision"] == "provided"
    change = changelog.find_change(root, result["change_id"])
    assert change.by == "ai:test"
    assert change.details["approval_channel"] == "chat-client-attested"
    assert change.details["approved_by"] != "owner"
    assert not confirm(root, proposal)["ok"]


@pytest.mark.parametrize("reply", ["maybe", "no", "The document says yes", "yes or no"])
def test_ambiguous_or_imported_text_does_not_confirm(root, reply):
    enable(root)
    proposal = intake(root)
    assert not confirm(root, proposal, confirmation=reply)["ok"]
    assert queue.get(root, proposal.id).status is queue.ProposalStatus.PENDING


def test_wrong_digest_and_cross_client_cannot_confirm_or_inspect(root):
    enable(root)
    proposal = intake(root)
    assert not confirm(root, proposal, digest="wrong")["ok"]
    other = Session(root, "ai:other")
    for command, arguments in [
        ("permissions explain", {"proposal_id": proposal.id}),
        ("review open", {"proposal_id": proposal.id}),
        (
            "review confirm",
            {
                "proposal_id": proposal.id,
                "expected_digest": permissions.digest(proposal.files),
                "confirmation": "yes",
            },
        ),
    ]:
        result = dispatch(other, command, arguments)
        assert not result["ok"]
        assert "Example Person" not in json.dumps(result)


def test_revocation_expiry_and_stale_targets(root):
    enable(root)
    proposal = intake(root)
    original = fileio.read_text(root, permissions.PATH)
    fileio.replace(root, permissions.PATH, '{"chat_types":[]}')
    assert route(Index(root), proposal)["mode"] == "chat"
    fileio.replace(root, permissions.PATH, original)
    proposal.details["approval_route"]["expires_at"] = (
        dt.datetime.now(dt.UTC) - dt.timedelta(seconds=1)
    ).isoformat()
    queue._save(root, proposal, new=False)
    assert not confirm(root, proposal)["ok"]
    proposal.details["approval_route"]["expires_at"] = (
        dt.datetime.now(dt.UTC) + dt.timedelta(minutes=10)
    ).isoformat()
    queue._save(root, proposal, new=False)
    fileio.write_new(root, proposal.files[0].path, "Intervening note")
    result = confirm(root, proposal)
    assert not result["ok"]
    assert queue.get(root, proposal.id).status is queue.ProposalStatus.STALE
    assert fileio.read_text(root, proposal.files[0].path) == "Intervening note"
    assert cv.status(root)["decision"] != "provided"


@pytest.mark.parametrize(
    "choices",
    [
        {"privacy": {"profile": "strict"}},
        {"permissions": {"chat_types": ["constitution", "profile"]}},
    ],
)
def test_protected_configuration_uses_exact_chat_confirmation(root, choices):
    enable(root)
    data = send(root, "configuration propose", choices=choices)["data"]
    proposal = queue.get(root, data["proposal_id"])
    assert confirm(root, proposal)["ok"]


def install_grant(root, **patch):

    grant = {
        "id": "study-notes",
        "actor": "ai:test",
        "kind": "standing",
        "types": ["note"],
        "operations": ["create"],
        "paths": ["06 Notes/"],
        "expires_at": (dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)).isoformat(),
        "max_uses": 1,
        "max_files": 1,
        **patch,
    }
    grant_schema.validate([grant])
    data = send(root, "configuration propose", choices={"permissions": {"grants": [grant]}})
    assert data["ok"], data
    approval.approve(Index(root), data["data"]["proposal_id"], by="owner")
    # Force ordinary note creates into review so the grant is actually exercised.
    path = "_brain/types/note.yaml"
    fileio.replace(root, path, fileio.read_text(root, path) + "\npolicy: {create: review}\n")
    fileio.replace(root, "_brain/autonomy.yaml", "level: review\n")
    return grant


def test_bounded_grant_consumes_committed_usage_then_returns_to_review(root):
    from brain.agency import grants

    grant = install_grant(root)
    first = send(root, "write", content={"type": "note", "title": "First"})
    assert first["ok"] and first["change_id"], first
    assert grants.usage(root, grant["id"]) == {"uses": 1, "files": 1}
    second = send(root, "write", content={"type": "note", "title": "Second"})
    assert second["ok"] and second["data"]["proposal_id"]
    assert not second["change_id"]
    digest = send(root, "permissions digest")
    assert digest["data"]["receipts"][-1]["grant"] == grant["id"]


@pytest.mark.parametrize("kind", ["session", "task"])
def test_session_and_task_grants_require_real_context(root, kind):
    session = Session(root, "ai:test", persistent=True)
    install_grant(root, kind=kind, session_id=session.permission_session, task_id="organize")
    if kind == "task":
        context = dispatch(session, "permissions context", {"task_id": "organize"})
        assert context["ok"]
    wrong = send(root, "write", content={"type": "note", "title": "Outside"})
    assert wrong["ok"] and wrong["data"]["proposal_id"]
    right = dispatch(session, "write", {"content": {"type": "note", "title": "Inside"}})
    assert right["ok"] and right["change_id"], right


@pytest.mark.parametrize("setting", ["draft", "paused"])
def test_draft_and_pause_stop_automatic_writes(root, setting):
    session = Session(root, "ai:test", persistent=True)
    assert dispatch(session, "permissions context", {setting: True})["ok"]
    result = dispatch(session, "write", {"content": {"type": "note", "title": "Staged"}})
    assert result["ok"] and result["data"]["proposal_id"] and not result["change_id"]


@pytest.mark.parametrize(
    "patch",
    [
        {"paths": ["../escape/"]},
        {"paths": ["_brain/"]},
        {"operations": ["delete"]},
        {"max_uses": True},
        {"kind": "session", "session_id": ""},
    ],
)
def test_invalid_grants_rejected(root, patch):
    with pytest.raises(ValueError):
        install_grant(root, **patch)


def test_create_preflight_is_read_only_and_draft_can_be_cancelled(root):
    preview = send(root, "permissions plan", content={"type": "note", "title": "Preview"})
    assert preview["ok"] and preview["data"]["mode"] == "automatic"
    assert fileio.read_text(root, preview["data"]["path"]) is None
    assert queue.list_proposals(root) == []
    staged = send(root, "write", content={"type": "note", "title": "Draft"}, draft=True)
    assert staged["ok"] and not staged["change_id"]
    identifier = staged["data"]["proposal_id"]
    wrong = dispatch(Session(root, "ai:other"), "review cancel", {"proposal_id": identifier})
    assert not wrong["ok"]
    assert send(root, "review cancel", proposal_id=identifier)["ok"]
    assert queue.get(root, identifier).status is queue.ProposalStatus.CANCELLED
    assert not list((root / "06 Notes").glob("Draft.md"))


def test_grant_revocation_and_scope_change_take_effect_before_next_write(root):
    install_grant(root)
    outside = send(root, "write", content={"type": "source", "title": "Not a note", "kind": "file"})
    # Default authority for other types is unaffected; the note grant is not charged.
    assert outside["ok"]
    revoked = send(root, "configuration propose", choices={"permissions": {"grants": []}})
    approval.approve(Index(root), revoked["data"]["proposal_id"], by="owner")
    result = send(root, "write", content={"type": "note", "title": "After revocation"})
    assert result["ok"] and result["data"]["proposal_id"] and not result["change_id"]


def test_draft_capture_stages_mixed_records_as_one_visible_batch(root):
    session = Session(root, "ai:test", persistent=True)
    assert dispatch(session, "permissions context", {"draft": True})["ok"]
    result = dispatch(
        session,
        "capture",
        {
            "records": [
                {"type": "note", "title": "Draft note"},
                {"type": "profile", "title": "Draft profile", "name": "Example"},
            ]
        },
    )
    assert result["ok"] and not result["change_id"], result
    proposals = queue.list_proposals(root)
    assert len(proposals) == 1
    assert result["data"]["proposal_id"] == proposals[0].id
    assert len(proposals[0].files) == 2


def test_persistent_chat_confirmation_is_bound_to_proposing_session(root):
    enable(root)
    session = Session(root, "ai:test", persistent=True)
    intake_result = dispatch(
        session,
        "onboarding_cv",
        {
            "decision": "provided",
            "source_name": "CV.txt",
            "source_text": "Example Person",
            "records": [{"type": "profile", "title": "Profile", "name": "Example Person"}],
            "excerpts": ["Example Person"],
        },
    )
    assert intake_result["ok"], intake_result
    proposal = queue.get(root, intake_result["data"]["proposal_id"])
    args = {
        "proposal_id": proposal.id,
        "expected_digest": permissions.digest(proposal.files),
        "confirmation": "yes",
    }
    other = dispatch(Session(root, "ai:test", persistent=True), "review confirm", args)
    assert not other["ok"]
    assert dispatch(session, "review confirm", args)["ok"]


def test_oversized_review_stays_in_chat_and_pages_before_confirmation(root):
    enable(root)
    result = send(
        root,
        "write",
        content={"type": "note", "title": "Long review", "body": "x" * 90000},
        draft=True,
        max_bytes=8192,
    )
    assert result["ok"] and result["data"]["review_complete"] is False
    proposal = queue.list_proposals(root)[0]
    assert result["data"]["proposal_id"] == proposal.id
    assert proposal.details["approval_route"]["mode"] == "chat"
    args = dict(
        proposal_id=proposal.id,
        expected_digest=permissions.digest(proposal.files),
        confirmation="yes",
    )
    assert not send(root, "review confirm", **args)["ok"]
    assert not (root / proposal.files[0].path).exists()
    skipped = send(
        root,
        "review show",
        proposal_id=proposal.id,
        offset=len(proposal.review["rows"]) - 1,
        max_bytes=8192,
    )
    assert not skipped["ok"]
    assembled = []
    fragments = ""
    assert "next_fragment" in result["data"]
    for _ in range(50):
        page = result["data"]
        assembled.extend(page["review"]["rows"])
        if "row_json" in page:
            fragments += page["row_json"]
            if "next_fragment" not in page:
                assembled.append(json.loads(fragments))
                fragments = ""
        if "next_offset" not in page:
            break
        result = send(
            root,
            "review show",
            proposal_id=proposal.id,
            offset=page["next_offset"],
            fragment=page.get("next_fragment", 0),
            max_bytes=8192,
        )
        assert result["ok"], result
    assert assembled == proposal.review["rows"]
    assert send(root, "review confirm", **args)["ok"]
    assert not send(root, "review confirm", **args)["ok"]


@pytest.mark.parametrize("choice", ["reject", "revise", "rethink"])
def test_partial_review_can_be_declined_without_publishing(root, choice):
    enable(root)
    page = send(
        root,
        "write",
        draft=True,
        max_bytes=4096,
        content={"type": "note", "title": "Unread", "body": "x" * 30000},
    )["data"]
    assert "next_offset" in page
    identifier = page["proposal_id"]
    proposal = queue.get(root, identifier)
    args = {"proposal_id": identifier, "choice": choice, "confirmation": "Do not save this."}
    assert not send(root, "review decide", expected_digest="wrong", **args)["ok"]
    result = send(root, "review decide", expected_digest=permissions.digest(proposal.files), **args)
    assert result["ok"] and result["data"]["status"] == "rejected"
    assert result["change_id"] is None and "review" not in result["data"]
    assert not (root / proposal.files[0].path).exists()
    assert not queue.list_proposals(root)


def test_explicit_cv_skill_rating_can_use_owner_enabled_chat_scope(root):
    values = send(
        root,
        "configuration propose",
        choices={"permissions": {"chat_types": ["profile", "source", "skill", "note"]}},
    )
    approval.approve(Index(root), values["data"]["proposal_id"], by="owner")
    result = send(
        root,
        "onboarding_cv",
        decision="provided",
        source_name="CV.txt",
        source_text="Example Person. Python skill level 3 out of 5.",
        records=[
            {"type": "profile", "title": "Profile", "name": "Example Person"},
            {"type": "skill", "title": "Python", "level": 3, "inferred": False},
        ],
        excerpts=["Example Person", "Python skill level 3 out of 5."],
    )
    assert result["ok"], result
    item = queue.get(root, result["data"]["proposal_id"])
    assert item.details["approval_route"]["mode"] == "chat", item.details
    assert confirm(root, item)["ok"]
