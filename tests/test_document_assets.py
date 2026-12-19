"""Native import and retrieval scenarios use an isolated installation and vault."""

from pathlib import Path

import pytest

from brain.app.bus import dispatch
from brain.app.session import Session
from brain.onboarding import gate, vault
from brain.onboarding.setup import local


@pytest.fixture
def environment(tmp_path, monkeypatch):
    root = tmp_path / "vault"
    vault._write_tree(root, vault._template_files(vault.TEMPLATE_ROOT))
    monkeypatch.setattr(local, "config_path", lambda: tmp_path / "installation.json")
    monkeypatch.setattr(local, "bound_vault", lambda: root)
    monkeypatch.setattr(gate, "check", lambda *_, **__: None)
    session = Session(root, "ai:test", persistent=True)
    assert dispatch(session, "session_start", {})["ok"]
    return session, tmp_path


def import_pdf(environment, *, edition="one", title="Employment CV"):
    session, folder = environment
    original = folder / "cv.pdf"
    original.write_bytes(b"%PDF-1.7\n\x00\xffexact-original\n%%EOF")
    result = dispatch(
        session,
        "document import",
        {
            "path": str(original),
            "content": {
                "title": title,
                "kind": "cv",
                "edition": edition,
                "family": "employment-cv",
            },
        },
    )
    assert result["ok"], result
    return result, original


def test_import_retrieve_find_and_duplicate_do_not_regenerate(environment):
    session, _ = environment
    created, original = import_pdf(environment)
    assert created["data"]["written"]
    ref = created["data"]["id"]
    retrieved = dispatch(session, "document get", {"ref": ref})
    assert retrieved["ok"], retrieved
    assert Path(retrieved["data"]["delivery"]["path"]).read_bytes() == original.read_bytes()
    original.unlink()
    assert dispatch(session, "document verify", {"ref": ref})["data"]["verified"]
    found = dispatch(session, "document find", {"filters": {"family": "employment-cv"}})
    assert len(found["data"]["documents"]) == 1
    duplicate, _ = import_pdf(environment)
    assert duplicate["data"]["duplicate"]
    assert duplicate["change_id"] is None


def test_readable_folders_preserve_different_originals_with_the_same_name(environment):
    session, _ = environment
    first, original = import_pdf(environment)
    folder = session.root / "Attachments/Documents/Personal/CVs"
    initial = original.read_bytes()
    assert (folder / "cv.pdf").read_bytes() == initial
    original.write_bytes(b"%PDF-1.7\nupdated\n%%EOF")
    second = dispatch(
        session,
        "document import",
        {"path": str(original), "content": {"title": "Updated CV", "kind": "cv"}},
    )
    assert second["ok"], second
    assert (folder / "cv (2).pdf").read_bytes() == original.read_bytes()
    assert (folder / "cv.pdf").read_bytes() == initial
    for result in (first, second):
        assert dispatch(session, "document verify", {"ref": result["data"]["id"]})["ok"]


def test_same_bytes_new_edition_share_original_without_overwriting(environment):
    session, _ = environment
    first, _ = import_pdf(environment)
    second, _ = import_pdf(environment, edition="two", title="Revised CV")
    assert second["data"]["written"]
    a = dispatch(session, "document get", {"ref": first["data"]["id"]})
    b = dispatch(session, "document get", {"ref": second["data"]["id"]})
    assert a["data"]["delivery"]["path"] == b["data"]["delivery"]["path"]
    ambiguous = dispatch(session, "document get", {"filters": {"family": "employment-cv"}})
    assert ambiguous["data"]["status"] == "ambiguous"


def test_retrieval_refuses_owner_modified_bytes(environment):
    session, _ = environment
    created, _ = import_pdf(environment)
    ref = created["data"]["id"]
    result = dispatch(session, "document get", {"ref": ref})
    Path(result["data"]["delivery"]["path"]).write_bytes(b"owner edit")
    refused = dispatch(session, "document get", {"ref": ref})
    assert not refused["ok"]
    assert "changed" in refused["errors"][0]["message"]


def test_explicit_preferred_edition_selects_the_existing_file(environment):
    session, _ = environment
    first, _ = import_pdf(environment)
    second, _ = import_pdf(environment, edition="two", title="Revised CV")
    result = dispatch(session, "document prefer", {"ref": second["data"]["id"]})
    assert result["ok"], result
    assert result["data"]["changed"]
    selected = dispatch(session, "document get", {"filters": {"family": "employment-cv"}})
    assert selected["data"]["document"]["id"] == second["data"]["id"]
    selected = dispatch(session, "document get", {"ref": first["data"]["id"]})
    assert selected["data"]["document"]["id"] == first["data"]["id"]


def test_managed_original_cannot_be_changed_with_an_ordinary_field_edit(environment):
    session, _ = environment
    created, _ = import_pdf(environment)
    result = dispatch(
        session,
        "update_field",
        {
            "ref": created["data"]["id"],
            "name": "sensitivity",
            "value": "confidential",
        },
    )
    assert not result["ok"]
    assert "migration" in result["errors"][0]["message"]


def test_denying_document_creation_leaves_no_asset_or_registration(environment):
    session, folder = environment
    rules = session.root / "12 Agency/My constitution.md"
    rules.write_text(
        "---\ntype: constitution\ntitle: Test\npolicy_rules:\n  docs:\n"
        "    clause: Do not create documents\n    operation: create\n"
        "    type: document\n    actor: ai\n---\n",
        encoding="utf-8",
    )
    original = folder / "example.pdf"
    original.write_bytes(b"%PDF-1.7\noriginal")
    result = dispatch(
        session, "document import", {"path": str(original), "content": {"title": "Denied"}}
    )
    assert not result["ok"]
    assert not list((session.root / "Attachments").rglob("example.pdf"))
    assert not (session.root / "_brain/assets/objects").exists()


def test_invalid_office_extension_and_confidential_import_fail_closed(environment):
    session, folder = environment
    original = folder / "not-a-workbook.xlsx"
    original.write_text("<html>error</html>")
    result = dispatch(
        session, "document import", {"path": str(original), "content": {"title": "Invalid"}}
    )
    assert not result["ok"]
    pdf = folder / "secret.pdf"
    pdf.write_bytes(b"%PDF-1.7\nconfidential")
    result = dispatch(
        session,
        "document import",
        {"path": str(pdf), "content": {"title": "Confidential", "sensitivity": "confidential"}},
    )
    assert not result["ok"]
    assert not (session.root / "_brain/assets/objects").exists()
