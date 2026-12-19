"""Attachment cleanup runs only against disposable vaults and installation settings."""

import json
import stat

import pytest

from brain.app.bus import dispatch
from brain.app.session import Session
from brain.onboarding import gate, management, vault
from brain.onboarding.setup import local as installation


@pytest.fixture
def root(tmp_path, monkeypatch):
    target = tmp_path / "vault"
    vault._write_tree(target, vault._template_files(vault.TEMPLATE_ROOT))
    monkeypatch.setattr(installation, "config_path", lambda: tmp_path / "install.json")
    monkeypatch.setattr(installation, "bound_vault", lambda: target.resolve())
    monkeypatch.setattr(gate, "check", lambda *_, **__: None)
    monkeypatch.setattr(management.terminal, "interactive", lambda: False)
    return target


def put(root, name, text="archived data"):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_cleanup_preview_and_chat_decision_preserve_unselected_files_and_actions(root):
    session = Session(root, "ai:test")
    selected = put(root, "Attachments/old/a.md.txt")
    keep = put(root, "Attachments/passport.pdf", "important document")
    runtime = put(root, "_brain/runtime/keep.json")
    other = dispatch(session, "maintenance plan", {"scope": "cache"})["data"]
    action = dispatch(session, "maintenance attachments", {"paths": ["Attachments/old"]})
    assert action["ok"], action
    preview = action["data"]
    assert preview["preview"]["remove"] == [str(selected)]
    assert selected.exists()
    result = dispatch(
        session,
        "action decide",
        {
            "action_id": preview["id"],
            "expected_digest": preview["digest"],
            "choice": "approve",
            "confirmation": "yes",
        },
    )
    assert result["ok"], result
    assert not selected.exists()
    assert keep.read_text() == "important document"
    assert runtime.exists()
    assert (installation.config_path().parent / "chat-actions" / (other["id"] + ".json")).exists()
    receipt = next((root / "_brain/state/attachment-cleanups").glob("*.json"))
    assert json.loads(receipt.read_text())["removed"][0]["path"] == "Attachments/old/a.md.txt"
    replay = dispatch(
        session,
        "action decide",
        {
            "action_id": preview["id"],
            "expected_digest": preview["digest"],
            "choice": "approve",
            "confirmation": "yes",
        },
    )
    assert not replay["ok"]


@pytest.mark.parametrize(
    "path",
    [
        "../outside",
        "Attachments/../Home.md",
        "E:/outside",
        "Attachments",
        "Attachments\\old",
        "_brain/state/secret",
        "/Attachments/old",
    ],
)
def test_cleanup_rejects_unsafe_paths(root, path):
    with pytest.raises(ValueError):
        management.attachment_plan([path])


def test_cleanup_blocks_body_and_document_references_without_revealing_note_text(root):
    put(root, "Attachments/old.md.txt")
    hidden = put(
        root,
        "06 Notes/private.md",
        "---\ntype: note\nsensitivity: confidential\n---\n[[Attachments/old.md.txt]]\n",
    )
    with pytest.raises(ValueError, match="still referenced") as error:
        management.attachment_plan(["Attachments/old.md.txt"])
    assert "private" not in str(error.value)
    hidden.unlink()
    put(
        root,
        "07 Sources/document.md",
        "---\ntype: document\nfile: '[[Attachments/old.md.txt]]'\n---\n",
    )
    with pytest.raises(ValueError, match="still referenced"):
        management.attachment_plan(["Attachments/old.md.txt"])


def test_cleanup_rejects_markdown_records_and_changed_previews(root, monkeypatch):
    put(root, "Attachments/record.md", "---\ntype: note\ntitle: Selected\n---\n")
    with pytest.raises(ValueError, match="record maintenance"):
        management.attachment_plan(["Attachments/record.md"])
    selected = put(root, "Attachments/old.txt")
    plan = management.plan('attachments:["Attachments/old.txt"]')
    selected.write_text("changed after preview")
    monkeypatch.setattr(management.terminal, "interactive", lambda: True)
    with pytest.raises(ValueError, match="changed after preview"):
        management.execute(plan)
    assert selected.read_text() == "changed after preview"
    assert not management.journal_path().exists()


def test_cleanup_requires_chat_consent(root):
    put(root, "Attachments/old.txt")
    with pytest.raises(ValueError, match="Confirm the exact maintenance"):
        management.execute(management.attachment_plan(["Attachments/old.txt"]))


def test_cleanup_refuses_late_files_in_selected_folder(root, monkeypatch):
    selected = put(root, "Attachments/old/first.txt")
    plan = management.attachment_plan(["Attachments/old"])
    late = put(root, "Attachments/old/new.txt")
    monkeypatch.setattr(management.terminal, "interactive", lambda: True)
    with pytest.raises(ValueError, match="changed after preview"):
        management.execute(plan)
    assert selected.exists() and late.exists()


def test_cleanup_refuses_linked_parent(root, monkeypatch):
    put(root, "Attachments/linked/old.txt")
    original = type(root).is_symlink
    monkeypatch.setattr(type(root), "is_symlink", lambda p: p.name == "linked" or original(p))
    with pytest.raises(ValueError, match="Linked attachment"):
        management.attachment_plan(["Attachments/linked/old.txt"])


def test_cleanup_rolls_back_if_receipt_write_fails(root, monkeypatch):
    selected = put(root, "Attachments/old.txt")
    selected.chmod(stat.S_IREAD)
    plan = management.attachment_plan(["Attachments/old.txt"])
    monkeypatch.setattr(management.terminal, "interactive", lambda: True)
    original = type(selected).write_bytes

    def fail_receipt(path, data):
        if path.parent.name == "attachment-cleanups":
            raise OSError("simulated disk failure")
        return original(path, data)

    monkeypatch.setattr(type(selected), "write_bytes", fail_receipt)
    with pytest.raises(OSError, match="simulated disk failure"):
        management.execute(plan)
    assert selected.read_text() == "archived data"
    assert not selected.stat().st_mode & stat.S_IWRITE
    assert not management.journal_path().exists()
    selected.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_cleanup_removes_only_selected_read_only_files(root, monkeypatch):
    selected = put(root, "Attachments/old.txt")
    keep = put(root, "Attachments/keep.txt")
    selected.chmod(stat.S_IREAD)
    keep.chmod(stat.S_IREAD)
    monkeypatch.setattr(management.terminal, "interactive", lambda: True)
    management.execute(management.attachment_plan(["Attachments/old.txt"]))
    assert not selected.exists()
    assert keep.exists() and not keep.stat().st_mode & stat.S_IWRITE
    keep.chmod(stat.S_IREAD | stat.S_IWRITE)
