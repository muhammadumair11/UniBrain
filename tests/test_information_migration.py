"""Information migration uses the real command bus on disposable vaults."""

import shutil
from pathlib import Path

import pytest

from brain.app.bus import dispatch
from brain.app.session import Session
from brain.entrypoints.cli import sessions
from brain.history.changelog import read_log
from brain.onboarding import gate, vault
from brain.onboarding.setup import local
from brain.skills import registry as skills


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Session:
    root = tmp_path / "vault"
    shutil.copytree(
        vault.TEMPLATE_ROOT,
        root,
        ignore=lambda folder, _: ["skills"] if folder.endswith("_brain") else [],
    )
    monkeypatch.setattr(gate, "check", lambda *_, **__: None)
    monkeypatch.setattr(gate, "status", lambda *_, **__: {"ready": True, "stage": "ready"})
    return Session(root, "ai:test", persistent=True)


def test_route_and_fail_closed(client: Session) -> None:
    result = dispatch(client, "route", {"request": "Migrate my old Obsidian vault"})
    assert result["ok"] and client.mode == "migration", result
    old = {"type": "note", "title": "Legacy"}
    for name, args in [
        ("document import", {"path": "old.md", "content": {}}),
        ("document import-run", {"plan": {}}),
        ("write", {"content": old}),
        ("append", {"ref": "profile", "heading": "Bio", "text": "dump"}),
        ("session_start", {"mode": "normal"}),
        ("update_field", {"ref": "profile", "name": "name", "value": "Mina\n# old"}),
    ]:
        rejected = dispatch(client, name, args)
        assert rejected["errors"][0]["code"] == "information-only", (name, rejected)
    dated = {"ref": "profile", "heading": "Bio", "text": "Detail", "date": "2025-04-02"}
    missing = dispatch(client, "append", dated)
    assert missing["errors"][0]["code"] == "unavailable-note", missing
    project = {"type": "project", "title": "Orchard"}
    for bad in [
        old,
        "raw Markdown",
        {"type": "source"},
        {"type": "document"},
        project | {"sections": {"Unknown": "Wrong heading"}},
        project | {"sections": {"Goal": "Summary\n## Hidden heading"}},
        project | {"sections": {"Goal": "![copy](old.pdf)"}},
        project | {"sections": {"Goal": "x" * 1801}},
        project | {"sections": {"Goal": "   "}},
        project | {"sections": ["Goal"]},
        project | {"body": "copied"},
        project | {"outcome": "x" * 601},
        project | {"legacy_dump": "copied"},
        project | {"sensitivity": "secret"},
        project | {"sensitivity": "confidential"},
        project | {"outcome": "![[old-scan.pdf]]"},
        project | {"summary": "## Hidden"},
        project | {"next_actions": ["| old | table |"]},
        project | {"area": "[[Attachments/old.pdf]]"},
    ]:
        result = dispatch(client, "capture", {"records": [project, bad]})
        assert result["errors"][0]["code"] == "information-only", result
    assert not list(client.root.rglob("Orchard.md"))


def test_typed_records_and_profile(client: Session) -> None:
    client.actor = "owner"
    start = dispatch(client, "session_start", {"mode": "migration"})
    assert start["ok"] and start["data"]["mode"] == "migration", start
    records = [
        {"type": "profile", "title": "Me", "name": "Mina"},
        {"type": "project", "title": "Orchard"},
        {"type": "task", "title": "Plant trees", "project": "[[Orchard]]"},
    ]
    result = dispatch(client, "capture", {"records": records})
    assert result["ok"] and result["change_id"], str(result["errors"])
    assert "Orchard" in next(client.root.rglob("Plant trees.md")).read_text(encoding="utf8")
    result = dispatch(client, "update_field", {"ref": "Me", "name": "location", "value": "Swabi"})
    assert result["ok"] and result["change_id"], result
    assert "Swabi" in next(client.root.rglob("Me.md")).read_text(encoding="utf8")


def test_reconstruct_and_enrich_without_replacing_prose(client: Session) -> None:
    client.actor = "owner"
    assert dispatch(client, "session_start", {"mode": "migration"})["ok"]
    goal = "Save water.\n\nDry weeks were exhausting the reserve."
    project = {"type": "project", "title": "Orchard", "sections": {"Goal": goal}}
    result = dispatch(client, "capture", {"records": [project]})
    assert result["ok"], result
    path = next(client.root.rglob("Orchard.md"))
    assert goal in path.read_text(encoding="utf8")
    edit = {"ref": "Orchard", "heading": "Status updates", "text": "The trial paused."}
    assert dispatch(client, "update_section", edit)["ok"]
    saved = path.read_text(encoding="utf8")
    assert goal in saved and edit["text"] in saved
    retry = dispatch(client, "update_section", edit)
    assert retry["ok"] and retry["change_id"] is None
    for change in [
        {"text": "Overwrite"},
        {"heading": "Extra", "create": True},
        {"text": "---\nlegacy: true\n---"},
    ]:
        assert not dispatch(client, "update_section", edit | change)["ok"]
    assert path.read_text(encoding="utf8") == saved


def test_replay_and_per_record_evidence(client: Session) -> None:
    client.actor = "owner"
    assert dispatch(client, "session_start", {"mode": "migration"})["ok"]
    project = {"type": "project", "title": "Orchard", "evidence_refs": ["Field diary p. 5"]}
    args = {"records": [project, project]}
    created = dispatch(client, "capture", args)
    assert created["ok"] and created["change_id"], created
    receipts = list(read_log(client.root))[-1].details["migration_records"]
    assert [v["evidence_refs"] for v in receipts.values()] == [["Field diary p. 5"]]
    again = dispatch(client, "capture", args)
    assert again["ok"] and again["change_id"] is None
    assert not dispatch(client, "capture", {"records": [project | {"phase": "new"}]})["ok"]
    new = {"type": "area", "title": "Farm"}
    mixed = dispatch(client, "capture", {"records": [project, new]})
    assert mixed["ok"] and mixed["change_id"]
    assert len(list(client.root.rglob("Orchard*.md"))) == 1
    link = {"ref": "Orchard", "name": "part_of", "target_ref": "Farm"}
    assert dispatch(client, "link", link)["ok"]
    assert dispatch(client, "link", link | {"name": "area"})["change_id"] is None


def test_migration_field_conflicts_and_reviewed_supplement(client: Session) -> None:
    client.actor = "owner"
    assert dispatch(client, "session_start", {"mode": "migration"})["ok"]
    project = {
        "type": "project",
        "title": "Orchard",
        "phase": "Trial",
        "next_actions": ["Measure"],
        "sections": {"Goal": "Save water."},
    }
    assert dispatch(client, "capture", {"records": [project]})["ok"]
    for name, value in [
        ("phase", None),
        ("phase", "Overwrite"),
        ("next_actions", []),
        ("next_actions", ["Replace"]),
        ("summary", "![[scan.pdf]]"),
    ]:
        args = {"name": name, "ref": "Orchard", "value": value}
        assert not dispatch(client, "update_field", args)["ok"]
    add = {"ref": "Orchard", "name": "next_actions", "value": ["Measure", "Repeat"]}
    assert dispatch(client, "update_field", add)["ok"]
    extra = {"ref": "Orchard", "heading": "Goal", "date": "2025-03-12", "text": "Reuse rain."}
    result = dispatch(client, "append", extra)
    assert result["ok"] and result["data"]["proposal_id"] and not result["change_id"]
    assert not dispatch(client, "append", extra)["ok"]
    saved = next(client.root.rglob("Orchard.md")).read_text(encoding="utf8")
    assert "Save water." in saved and "Reuse rain." not in saved


def test_ordered_repair_and_historical_placement(client: Session) -> None:
    client.actor = "owner"
    assert dispatch(client, "session_start", {"mode": "migration"})["ok"]
    offer = {
        "type": "opportunity",
        "title": "Garden grant",
        "kind": "grant",
        "provider": "Garden",
        "posting_url": "https://example.org/grant",
        "sections": {"Application": "Send a proposal."},
    }
    choice = {"type": "decision", "title": "Plot choice", "decided_on": "2023-09-15"}
    result = dispatch(client, "capture", {"records": [offer, choice]})
    assert result["ok"], result
    assert list(client.root.rglob("2023-09-15 Plot choice.md"))
    path = next(client.root.rglob("Garden grant.md"))
    saved = path.read_text(encoding="utf8")
    path.write_text(saved.replace("## Eligibility", ""), encoding="utf8")
    args = {"ref": "Garden grant", "heading": "Eligibility", "text": "Local farms.", "create": True}
    result = dispatch(client, "update_section", args)
    assert result["ok"], result
    saved = path.read_text(encoding="utf8")
    assert saved.index("Local farms.") < saved.index("## Funding") < saved.index("Send a proposal.")


def test_generated_client_guidance_matches_migration_contract(tmp_path: Path) -> None:
    root = vault.TEMPLATE_ROOT.parent
    skills.sync(tmp_path)
    for base in skills.CLIENT_DIRS:
        folder = tmp_path / base / "import"
        guide = (folder / "SKILL.md").read_text(encoding="utf8")
        tools = (folder / "unibrain.yaml").read_text(encoding="utf8")
        assert "evidence_refs" in guide and "update_section" in guide
        assert "update_section" in tools and "append" in tools
        assert "No raw Markdown, bodies, sections" not in guide
    heading = "## Moving information from another system"
    start = (root / "docs/ai/START.md").read_text(encoding="utf8")
    section = start.split(heading)[1].split("\n## ")[0].strip()
    for name in ("README.md", ".github/copilot-instructions.md", "docs/ai/FOUNDATION.md"):
        assert section in (root / name).read_text(encoding="utf8")


@pytest.mark.parametrize(
    "label",
    [
        r"C:\Users\Example\private.pdf",
        "/home/example/private.txt",
        r"\\server\folder\private",
        "file:///private/notes",
        "Source: ~/notes",
        "Source: %2Fhome%2Fprivate",
        "../old.txt",
    ],
)
def test_private_citations_rejected(client: Session, label: str) -> None:
    assert dispatch(client, "session_start", {"mode": "migration"})["ok"]
    record = {"type": "area", "title": "Farm", "evidence_refs": [label]}
    assert not dispatch(client, "capture", {"records": [record]})["ok"]


def test_migration_review_displays_citations_and_groups(client: Session) -> None:
    assert dispatch(client, "session_start", {"mode": "migration"})["ok"]
    records = [
        {"type": "area", "title": "Farm", "evidence_refs": ["Field diary p. 2"]},
        {"type": "project", "title": "Fruit", "area": "[[Farm]]"},
        {"type": "area", "title": "Water", "evidence_refs": ["https://example.org/report"]},
    ]
    result = dispatch(client, "capture", {"records": records, "draft": True})
    assert result["ok"], result
    proposal = result["data"]["proposal_id"]
    view = dispatch(client, "review show", {"proposal_id": proposal, "max_bytes": 128000})
    assert view["ok"], view
    review = view["data"]["review"]
    assert sorted(len(g["paths"]) for g in review["groups"]) == [1, 2]
    assert "Field diary p. 2" in review["table_markdown"]
    assert "https://example.org/report" in review["table_markdown"]
    single = next(g["id"] for g in review["groups"] if len(g["paths"]) == 1)
    approved = dispatch(
        client,
        "review decide",
        {
            "proposal_id": proposal,
            "expected_digest": review["approval"]["digest"],
            "groups": [single],
            "choice": "approve",
            "confirmation": "yes",
        },
    )
    assert approved["ok"], approved
    assert "https://example.org/report" in next(client.root.rglob("Water.md")).read_text("utf8")
    assert not list(client.root.rglob("Farm.md"))


def test_hidden_targets_and_purpose_preservation(client: Session) -> None:
    client.actor = "owner"
    hidden = {"type": "area", "title": "Private area", "sensitivity": "confidential"}
    assert dispatch(client, "capture", {"records": [hidden]})["ok"]
    client.actor = "ai:test"
    assert dispatch(client, "session_start", {"mode": "migration"})["ok"]
    project = {"type": "project", "title": "Orchard"}
    link = "[[Private area]]"
    assert not dispatch(client, "capture", {"records": [project | {"area": link}]})["ok"]
    assert dispatch(client, "capture", {"records": [project]})["ok"]
    edit = {"ref": "Orchard", "name": "area", "value": link}
    assert not dispatch(client, "update_field", edit)["ok"]
    scoped = {"type": "area", "title": "Trials", "use_limits": {"only_for": ["research"]}}
    result = dispatch(client, "capture", {"records": [scoped]})
    assert result["ok"], result
    assert "only_for" in next(client.root.rglob("Trials.md")).read_text("utf8")
    assert not dispatch(client, "update_field", edit | {"value": "[[Trials]]"})["ok"]
    bad = scoped | {"title": "Bad", "use_limits": {"only_for": [""]}}
    assert not dispatch(client, "capture", {"records": [bad]})["ok"]


def test_pending_link_is_rechecked_before_approval(client: Session) -> None:
    client.actor = "owner"
    assert dispatch(client, "capture", {"records": [{"type": "area", "title": "Farm"}]})["ok"]
    client.actor = "ai:test"
    assert dispatch(client, "session_start", {"mode": "migration"})["ok"]
    record = {"type": "project", "title": "Fruit", "area": "[[Farm]]"}
    proposal = dispatch(client, "capture", {"records": [record], "draft": True})["data"]
    owner = Session(client.root, "owner")
    change = {"ref": "Farm", "name": "sensitivity", "value": "confidential"}
    assert dispatch(owner, "update_field", change)["ok"]
    decision = {
        "proposal_id": proposal["proposal_id"],
        "expected_digest": proposal["review"]["approval"]["digest"],
        "confirmation": "yes",
    }
    result = dispatch(client, "review confirm", decision)
    assert not result["ok"] and not list(client.root.rglob("Fruit.md"))


def test_cli_persistence(client: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sessions, "folder", lambda: tmp_path / "sessions")
    with sessions.opened("new", root=client.root, actor=client.actor, role=None, starting=True) as (
        key,
        first,
    ):
        result = dispatch(first, "session_start", {"topic": "Migrate my old vault"})
        assert result["ok"] and first.mode == "migration", result
    with sessions.opened(key, root=client.root, actor=client.actor, role=None, starting=False) as (
        _,
        second,
    ):
        assert second.mode == "migration"
        assert not dispatch(second, "write", {"content": "old"})["ok"]


def test_web_source_keeps_summary_outside_migration(client: Session) -> None:
    client.actor = "owner"
    source = {
        "type": "source",
        "title": "Irrigation study",
        "url": "https://example.org/study",
        "kind": "web",
        "author": ["A. Researcher"],
        "sections": {
            "Summary": "Water use fell.",
            "Key points": "Only one site was studied.",
            "My thoughts": "Compare this with the next trial.",
        },
    }
    synthesis = {
        "type": "note",
        "title": "Water evidence",
        "about": ["[[Irrigation study]]"],
        "sections": {"Notes": "Only one site was studied (https://example.org/study)."},
    }
    result = dispatch(client, "capture", {"records": [source, synthesis]})
    assert result["ok"], result
    saved = next(client.root.rglob("Irrigation study.md")).read_text(encoding="utf8")
    assert "Water use fell." in saved and "Only one site was studied." in saved
    assert "A. Researcher" in saved and "https://example.org/study" in saved
    assert "Compare this with the next trial." in saved
    note = next(client.root.rglob("Water evidence.md")).read_text(encoding="utf8")
    assert "about:" in note and "Irrigation study" in note and "https://example.org/study" in note


def test_ordinary_capture_and_explicit_origin(client: Session) -> None:
    note = {"type": "note", "title": "Meeting"}
    assert dispatch(client, "capture", {"records": [note]})["ok"]
    result = dispatch(client, "capture", {"records": [note], "origin": "migration: old vault"})
    assert result["errors"][0]["code"] == "information-only"


@pytest.mark.parametrize("name", ["old.md", "report.txt"])
def test_file_exception_is_exact(
    client: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setattr(local, "config_path", lambda: tmp_path / "installation.json")
    monkeypatch.setattr(local, "bound_vault", lambda: client.root)
    folder = tmp_path / "previous"
    folder.mkdir()
    if name == "report.txt":
        (folder / ".obsidian").mkdir()
    original = folder / name
    original.write_text("Original words.", encoding="utf8")
    args = {"path": str(original), "content": {"title": "Explicit original"}}
    for changed in [True, False]:
        preview = dispatch(client, "document import", args)
        assert preview["ok"], preview
        packet = preview["data"]
        assert not packet["applied"] and packet["preview"]["copy_digest"]
        assert not (client.root / "Attachments/Documents").exists()
        if changed:
            original.write_text("New edition.", encoding="utf8")
        outcome = dispatch(
            client,
            "action decide",
            {
                "action_id": packet["id"],
                "expected_digest": packet["digest"],
                "choice": "approve",
                "confirmation": "yes",
            },
        )
        if changed:
            assert outcome["errors"][0]["code"] == "changed-original", outcome
        else:
            assert outcome["ok"] and outcome["change_id"], outcome


def test_batch_cannot_copy_vault_files(client: Session, tmp_path: Path) -> None:
    old = tmp_path / "old"
    (old / ".obsidian").mkdir(parents=True)
    (old / "report.txt").write_text("Old report", encoding="utf8")
    plan = dispatch(client, "document import-plan", {"path": str(old)})
    assert plan["ok"], plan
    outcome = dispatch(client, "document import-run", {"plan": plan["data"]})
    assert not outcome["ok"] and not (client.root / "Attachments/Documents").exists()


def test_ai_migration_review(client: Session) -> None:
    assert dispatch(client, "session_start", {"mode": "migration"})["ok"]
    proposed = dispatch(
        client, "capture", {"records": [{"type": "project", "title": "Orchard"}], "draft": True}
    )
    assert proposed["ok"] and proposed["data"]["proposal_id"], proposed
    from brain.write import queue

    proposal = queue.get(client.root, proposed["data"]["proposal_id"])
    assert proposal and proposal.details["migration"] == "information-only"
    assert not list(client.root.rglob("Orchard.md"))
