"""One contract per port (``brain.kernel.ports``), run against the real adapter and its
in-memory double (``support.doubles``): the double may only be used where it behaves the same."""

import shutil
import threading
from pathlib import Path

import pytest
from support import doubles

from brain.history.changelog import FileChange, apply_changes
from brain.history.git_adapter import GitHistory
from brain.index.store import Index
from brain.kernel.io.adapters import FsVault, OsLock
from brain.kernel.io.lock import LockBusyError
from brain.kernel.types.resolve import load_registry
from brain.meaning import store as meaning
from brain.meaning.vector_adapter import StoredVectors
from brain.onboarding import vault
from brain.secrets.adapter import VaultSecrets
from brain.secrets.store import SecretStoreError

NOTE_ID = "01ARZ3NDEKTSV4RRFFQ69G5FAV"


@pytest.fixture(params=["real", "double"])
def store(request, tmp_path):
    return FsVault(tmp_path) if request.param == "real" else doubles.MemoryVault()


def test_vault_store_reads_writes_and_never_overwrites(store) -> None:
    assert store.read_text("a/b.md") is None
    store.write_new("a/b.md", "one\r\ntwo ✓")
    assert store.read_text("a/b.md") == "one\r\ntwo ✓"
    with pytest.raises(FileExistsError):
        store.write_new("a/b.md", "other")
    assert store.read_text("a/b.md") == "one\r\ntwo ✓"
    store.replace("a/b.md", "three")
    store.write_new("c.md", "")
    assert list(store.files()) == ["a/b.md", "c.md"]
    store.remove("a/b.md")
    assert store.read_text("a/b.md") is None and list(store.files()) == ["c.md"]
    with pytest.raises(FileNotFoundError):
        store.remove("a/b.md")


@pytest.mark.parametrize("outside", ["../x.md", "a/../../x.md", "/etc/passwd"])
def test_vault_store_refuses_paths_outside_the_vault(store, outside: str) -> None:
    with pytest.raises(ValueError, match="outside the vault"):
        store.write_new(outside, "x")
    with pytest.raises(ValueError, match="outside the vault"):
        store.read_text(outside)


@pytest.fixture(params=["real", "double"])
def lock(request, tmp_path):
    return OsLock(tmp_path) if request.param == "real" else doubles.MemoryLock()


def test_lock_is_reentrant_and_names_its_holder(lock) -> None:
    with lock.hold(by="ai:one"):
        with lock.hold(by="ai:one"):
            assert lock.holder()["by"] == "ai:one"
        assert lock.holder()["by"] == "ai:one"


def test_lock_keeps_other_threads_out(lock) -> None:
    held, release, outcome = threading.Event(), threading.Event(), []

    def first() -> None:
        with lock.hold(by="ai:first"):
            held.set()
            release.wait(5)

    thread = threading.Thread(target=first)
    thread.start()
    held.wait(5)
    try:
        with lock.hold(by="ai:second", timeout=0.2):
            outcome.append("entered")
    except LockBusyError:
        outcome.append("busy")
    release.set()
    thread.join()
    assert outcome == ["busy"]
    with lock.hold(by="ai:second", timeout=1):
        assert lock.holder()["by"] == "ai:second"


@pytest.fixture(params=["real", "double"])
def secrets(request, tmp_path):
    return VaultSecrets(tmp_path) if request.param == "real" else doubles.MemorySecrets()


def test_secret_vault_seals_values_behind_the_master_password(secrets) -> None:
    with pytest.raises(SecretStoreError):
        secrets.initialize("")
    secrets.initialize("correct horse")
    with pytest.raises(SecretStoreError):
        secrets.initialize("again")
    with pytest.raises(SecretStoreError):
        secrets.authenticate("wrong")
    key = secrets.authenticate("correct horse")
    with pytest.raises(SecretStoreError):
        secrets.read(NOTE_ID, key)
    secrets.save(NOTE_ID, key, "s3cret")
    assert secrets.read(NOTE_ID, key) == "s3cret"
    with pytest.raises(SecretStoreError):
        secrets.save(NOTE_ID, key, "replaced")
    secrets.save(NOTE_ID, key, "rotated", rotate=True)
    assert secrets.read(NOTE_ID, key) == "rotated"
    with pytest.raises(SecretStoreError):
        secrets.read(NOTE_ID, bytes(32))


@pytest.fixture(params=["real", "double"])
def history(request, tmp_path):
    if request.param == "real" and shutil.which("git") is None:
        pytest.skip("git is not installed")
    return GitHistory(tmp_path) if request.param == "real" else doubles.MemoryHistory(tmp_path)


def _change(root: Path, name: str) -> None:
    apply_changes(root, op="test", by="owner", files=[FileChange(name, None, name)], consent=None)


def test_history_batches_changes_into_commits(history, tmp_path: Path) -> None:
    _change(tmp_path, "a.md")
    assert history.commit(by="owner").status == "no-repository"
    assert history.messages() == []
    first = history.commit(by="owner", init=True)
    assert first.status == "committed" and first.changes == 1
    assert history.commit(by="owner").status == "nothing-to-commit"
    _change(tmp_path, "b.md")
    _change(tmp_path, "c.md")
    second = history.commit(by="owner", reason="two notes")
    assert second.status == "committed" and second.changes == 2
    assert len(history.messages()) == 2


class _StubEmbedder:
    """A tiny deterministic embedder: the contract tests the adapter, not the model."""

    name = "stub-v1"

    def embed(self, texts):
        return [[float(ord(char) % 7) for char in text[:32].ljust(32, " ")] for text in texts]


@pytest.fixture(params=["real", "double"])
def vectors(request, tmp_path):
    root = tmp_path / "vault"
    shutil.copytree(vault.TEMPLATE_ROOT, root)
    for title in ("Apples", "Bananas", "Cherries"):
        (root / "06 Notes").mkdir(exist_ok=True)
        text = f"---\ntype: note\ntitle: {title}\n---\nAll about {title.lower()} and fruit.\n"
        (root / "06 Notes" / f"{title}.md").write_text(text, encoding="utf-8")
    embedder = _StubEmbedder()
    meaning.refresh(Index(root), load_registry(root), embedder)
    real = StoredVectors(root, embedder)
    if request.param == "real":
        return real
    return doubles.MemoryVectors(
        real.vectors({p.relative_to(root).as_posix() for p in root.rglob("*.md")})
    )


def test_vector_source_returns_only_what_was_asked(vectors) -> None:
    wanted = {"06 Notes/Apples.md", "06 Notes/Cherries.md", "06 Notes/Missing.md"}
    found = vectors.vectors(wanted)
    assert list(found) == ["06 Notes/Apples.md", "06 Notes/Cherries.md"]
    sizes = {len(v) for sections in found.values() for v in sections}
    assert len(sizes) == 1 and all(found.values())
    assert vectors.vectors(set()) == {}
