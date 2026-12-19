"""Library workflows verify native bytes, private delivery, archive conversion and backups."""

import base64
import io
import json
import zipfile
import zlib
from pathlib import Path

import pytest
from test_document_assets import environment as environment
from test_document_assets import import_pdf

from brain.app.bus import dispatch
from brain.app.session import Session
from brain.history import changelog
from brain.kernel.access.visibility import Access
from brain.kernel.blocks.digest import sha256_bytes
from brain.onboarding.vault.backup import BACKUP_AAD, backup, restore_backup
from brain.secrets import binary
from brain.secrets.store import _b64, _derive, _seal


def test_batch_resume_and_source_change_refusal(environment):
    session, folder = environment
    originals = folder / "originals"
    originals.mkdir()
    for name in ("a.txt", "b.txt"):
        (originals / name).write_text("A different " + name)
    plan = dispatch(session, "document import-plan", {"path": str(originals)})
    assert plan["ok"], plan
    planned = plan["data"]
    first = dispatch(session, "document import-run", {"plan": planned, "limit": 1})
    assert first["ok"] and first["data"]["next_cursor"] == 1
    second = dispatch(session, "document import-run", {"plan": planned, "cursor": 1})
    assert second["data"]["done"]
    retry = dispatch(session, "document import-run", {"plan": planned})
    assert all(r["result"]["data"]["duplicate"] for r in retry["data"]["receipts"])
    (originals / "a.txt").write_text("Changed after planning")
    assert not dispatch(session, "document import-run", {"plan": planned})["ok"]


def test_encrypted_original_and_grant_bound_delivery(environment):
    session, folder = environment
    key = b"k" * 32
    owner = Session(session.root, "owner", access=Access(confidential=True, note_key=key))
    original = folder / "private.pdf"
    content = b"%PDF-1.7\nprivate-original-content\x00\xff"
    original.write_bytes(content)
    created = dispatch(
        owner,
        "document import",
        {
            "path": str(original),
            "content": {"title": "Private example", "sensitivity": "confidential"},
        },
    )
    assert created["ok"], created
    assert created["data"]["written"], created
    ref = created["data"]["id"]
    assert not dispatch(session, "document get", {"ref": ref})["ok"]
    assert not dispatch(session, "document find", {})["data"]["documents"]
    duplicate = dispatch(
        owner,
        "document import",
        {
            "path": str(original),
            "content": {"title": "Private example", "sensitivity": "confidential"},
        },
    )
    assert duplicate["data"]["duplicate"], duplicate
    for path in session.root.rglob("*"):
        if path.is_file():
            assert b"private-original-content" not in path.read_bytes(), path
    generation = session.confidential.generation()
    assert session.confidential.authorize("application", generation, key)
    delivered = dispatch(session, "document get", {"ref": ref, "purpose": "application"})
    assert delivered["ok"], delivered
    path = Path(delivered["data"]["delivery"]["path"])
    assert path.read_bytes() == content
    assert not dispatch(session, "document get", {"ref": ref, "purpose": "unrelated"})["ok"]
    session.confidential.revoke()
    assert not path.exists()
    assert not dispatch(session, "document get", {"ref": ref, "purpose": "application"})["ok"]


def test_stream_crypto_refuses_tampering_and_wrong_associated_data():
    encrypted = io.BytesIO()
    binary.seal(io.BytesIO(b"original"), encrypted, b"k" * 32, aad=b"identity")
    encrypted.seek(0)
    plain = io.BytesIO()
    binary.unseal(encrypted, plain, b"k" * 32, aad=b"identity", limit=100)
    assert plain.getvalue() == b"original"
    from cryptography.exceptions import InvalidTag

    encrypted.seek(0)
    with pytest.raises(InvalidTag):
        binary.unseal(encrypted, io.BytesIO(), b"k" * 32, aad=b"other", limit=100)


def test_backup_restores_visible_files_and_immutable_objects(environment):
    session, folder = environment
    created, original = import_pdf(environment)
    target = folder / "vault.brain-backup"
    backup(session.root, target, "test-only-password")
    restored = folder / "restored"
    restore_backup(target, restored, "test-only-password")
    assert list((restored / "_brain/assets/objects").rglob("*"))
    actual = next((restored / "Attachments/Documents").rglob("cv.pdf"))
    assert actual.read_bytes() == original.read_bytes()
    assert (restored / created["data"]["path"]).exists()


def test_legacy_version_one_backup_remains_readable(tmp_path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("Attachments/legacy.pdf", b"exact legacy bytes")
    salt = b"s" * 16
    packet = {
        "version": 1,
        "salt": _b64(salt),
        **_seal(_derive("test-only-password", salt), buffer.getvalue(), BACKUP_AAD),
    }
    path = tmp_path / "legacy.brain-backup"
    path.write_text(json.dumps(packet))
    restored = tmp_path / "restored"
    restore_backup(path, restored, "test-only-password")
    assert (restored / "Attachments/legacy.pdf").read_bytes() == b"exact legacy bytes"


def test_archive_conversion_is_exact_and_idempotent(environment):
    session, _ = environment
    content = b"Historical exact original \x00\xff"
    digest = sha256_bytes(content)
    payload = base64.b64encode(zlib.compress(content)).decode()
    archived = dispatch(
        session,
        "write",
        {
            "content": {
                "type": "source",
                "title": "Archive UB - original - " + digest[:10],
                "kind": "file",
                "sections": {
                    "Summary": "- UB: documents/original.txt\n\nSHA-256: "
                    + digest
                    + "\nOriginal bytes: "
                    + str(len(content)),
                    "Original file payload": "```base64-zlib\n" + payload + "\n```",
                },
            }
        },
    )
    assert archived["ok"], archived
    ref = archived["data"]["id"]
    planned = dispatch(session, "document recover-plan", {"refs": [ref]})
    assert planned["ok"], planned
    result = dispatch(session, "document recover-run", {"plan": planned["data"]})
    assert result["ok"], result
    receipt = result["data"]["receipts"][0]["result"]
    assert receipt["ok"], receipt
    delivered = dispatch(session, "document get", {"ref": receipt["data"]["id"]})
    assert Path(delivered["data"]["delivery"]["path"]).read_bytes() == content
    repeated = dispatch(session, "document recover-run", {"plan": planned["data"]})
    assert repeated["data"]["receipts"][0]["result"]["data"]["duplicate"]
    assert dispatch(session, "read", {"ref": ref})["ok"]


def test_docx_extraction_retains_original_and_boundaries(environment):
    session, folder = environment
    source = folder / "example.docx"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="test"><w:p><w:r>'
            "<w:t>Learning example</w:t></w:r></w:p></w:document>",
        )
    imported = dispatch(
        session, "document import", {"path": str(source), "content": {"title": "Example DOCX"}}
    )
    extracted = dispatch(session, "document text", {"ref": imported["data"]["id"]})
    assert extracted["ok"], extracted
    assert extracted["data"]["status"] == "extracted"
    assert extracted["data"]["units"][0]["text"] == "Learning example"
    indexed = dispatch(session, "document index-text", {"ref": imported["data"]["id"]})
    assert indexed["ok"], indexed
    duplicate = dispatch(session, "document index-text", {"ref": imported["data"]["id"]})
    assert duplicate["data"]["duplicate"]
    found = dispatch(session, "document find", {"query": "Learning example"})
    assert found["data"]["documents"][0]["id"] == imported["data"]["id"]


def test_undo_retains_original_needed_by_another_edition(environment):
    session, _ = environment
    first, _ = import_pdf(environment)
    second, _ = import_pdf(environment, edition="two", title="Revised CV")
    changelog.undo(session.root, first["change_id"], by="owner", consent=None)
    retrieved = dispatch(session, "document get", {"ref": second["data"]["id"]})
    assert retrieved["ok"], retrieved
    assert Path(retrieved["data"]["delivery"]["path"]).exists()


def test_cleanup_preserves_binary_history_after_document_removal(environment):
    from brain.onboarding.management.cleanup import _refuse_referenced

    session, _ = environment
    created, _ = import_pdf(environment)
    retrieved = dispatch(session, "document get", {"ref": created["data"]["id"]})
    path = Path(retrieved["data"]["delivery"]["path"])
    (session.root / created["data"]["path"]).unlink()
    with pytest.raises(ValueError, match="retained"):
        _refuse_referenced(session.root, {path})


def test_real_pdf_without_embedded_text_reports_visual_review(environment):
    library = pytest.importorskip("pypdf")
    session, folder = environment
    original = folder / "blank.pdf"
    writer = library.PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(original)
    created = dispatch(
        session, "document import", {"path": str(original), "content": {"title": "Blank PDF"}}
    )
    text = dispatch(session, "document text", {"ref": created["data"]["id"]})
    assert text["ok"], text
    assert text["data"]["status"] == "no-text"
    assert any("OCR" in warning for warning in text["data"]["warnings"])


def test_long_text_units_have_explicit_character_cursors(environment):
    session, folder = environment
    original = folder / "long.txt"
    original.write_text("A" * 9000)
    created = dispatch(
        session, "document import", {"path": str(original), "content": {"title": "Long text"}}
    )
    ref = created["data"]["id"]
    first = dispatch(session, "document text", {"ref": ref, "limit": 1})
    unit = first["data"]["units"][0]
    assert unit["total_characters"] == 9000
    assert unit["next_text_offset"] == 4000
    last = dispatch(session, "document text", {"ref": ref, "text_offset": 8000})
    assert last["data"]["units"][0]["text"] == "A" * 1000
    assert last["data"]["units"][0]["next_text_offset"] is None
