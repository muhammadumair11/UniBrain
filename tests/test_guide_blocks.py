"""UniBrain's block in a client guide (AGENTS.md, CLAUDE.md, GEMINI.md): written below the
owner's own text, refreshed in place, a copy kept before a changed block is replaced, and
removed on disconnect without touching the owner's text. Synthetic files only."""

import shutil
from pathlib import Path

import pytest

from brain.onboarding import integration_cleanup
from brain.onboarding.setup import clients, guides, local
from brain.onboarding.setup.env import Env

REPO = Path(__file__).resolve().parents[1]
OWNER = "My own instructions.\n"


@pytest.fixture
def checkout(tmp_path: Path) -> tuple[Env, Path]:
    source = tmp_path / "checkout"
    (source / "docs/ai").mkdir(parents=True)
    shutil.copy(REPO / "docs/ai/START.md", source / "docs/ai/START.md")
    env = Env(
        platform="darwin", home=tmp_path / "home", source=source, settings=tmp_path / "s.json"
    )
    return env, source


def test_block_goes_below_the_owner_text_and_converges(checkout: tuple[Env, Path]) -> None:
    env, source = checkout
    for name in guides.GUIDES:
        (source / name).write_text(OWNER)
    guides.provision(env)
    first = {name: (source / name).read_text() for name in guides.GUIDES}
    wanted = guides.block(source)
    assert wanted is not None
    for text in first.values():
        assert text.startswith(OWNER) and text.endswith(wanted) and text.count(guides.MARKER) == 1
        assert guides.state(text, wanted) == "present"
    guides.provision(env)
    assert first == {name: (source / name).read_text() for name in guides.GUIDES}


def test_a_changed_block_is_replaced_and_a_copy_kept(checkout: tuple[Env, Path]) -> None:
    env, source = checkout
    guide = source / "AGENTS.md"
    old = f"Mine.\n\n{guides.MARKER}\n# Some older title\nold text\n\nMy note below the block.\n"
    guide.write_text(old)
    wanted = guides.block(source)
    assert wanted is not None
    assert guides.state(old, wanted) == "update"
    assert "My note below the block." in guides.removed_lines(old, wanted)
    guides.provision(env)
    first = guide.read_text()
    guides.provision(env)
    assert guide.read_text() == first, "a second run changes nothing"
    assert first.startswith("Mine.\n\n") and first.count(guides.MARKER) == 1
    assert guides.state(first, wanted) == "present"
    copies = list((env.settings.parent / "guide-backups").iterdir())
    assert [p.name.split(".")[0] for p in copies] == ["AGENTS"]
    assert copies[0].read_text() == old


def test_disconnect_removes_only_the_block(
    checkout: tuple[Env, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    env, source = checkout
    for name in guides.GUIDES:
        (source / name).write_text(f"{OWNER}\n{guides.MARKER}\n# An older UniBrain block\ntext\n")
    (source / "GEMINI.md").write_text(f"{guides.MARKER}\n# Only ours\n")
    monkeypatch.setattr(local, "installation_root", lambda: source)
    monkeypatch.setattr(clients, "detected", lambda *_: {})
    monkeypatch.setattr(Env, "current", classmethod(lambda cls: env))
    changes = integration_cleanup.prepare(None)
    for name in ("AGENTS.md", "CLAUDE.md"):
        assert changes[source / name] == OWNER.rstrip("\n").encode() + b"\n"
    assert changes[source / "GEMINI.md"] is None, "a file holding only our block is removed"
