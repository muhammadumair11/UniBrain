"""Put the AI-client guide files and skills into this installation's source checkout.

``AGENTS.md``, ``CLAUDE.md`` and ``GEMINI.md`` get the start guide (``docs/ai/START.md``) after a
marker line. Everything from the first marker to the end of the file is UniBrain's block: it
is replaced when the start guide changes (a copy of the old file is kept beside the
installation settings first) and removed on disconnect, while anything above the marker is
kept. Skills are copied to where clients find them. Machine settings and private notes are
never written here.
"""

from datetime import UTC, datetime
from pathlib import Path

from brain.kernel.io import fileio
from brain.onboarding.setup import client_commands
from brain.onboarding.setup.env import Env

MARKER = "<!-- UniBrain initialization -->"
GUIDES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
SHOWN_LINES = 20


def block(source: Path) -> str | None:
    """UniBrain's block as it should read now, or None without a start guide."""
    start = source / "docs/ai/START.md"
    return MARKER + "\n" + start.read_text(encoding="utf-8") if start.is_file() else None


def owner_part(text: str) -> str | None:
    """The text above UniBrain's block, or None when the file has no block of ours."""
    at = text.find(MARKER)
    return None if at < 0 else text[:at].rstrip()


def state(text: str | None, wanted: str) -> str:
    """How a guide file stands: add, add below, update or present."""
    if text is None:
        return "add"
    at = text.find(MARKER)
    if at < 0:
        return "add below"
    return "present" if text[at:] == wanted else "update"


def removed_lines(text: str | None, wanted: str) -> list[str]:
    """Lines of the current block that an update drops, such as notes added below it."""
    at = -1 if text is None else text.find(MARKER)
    if text is None or at < 0:
        return []
    keep = set(wanted.splitlines())
    gone = [line for line in text[at:].splitlines() if line.strip() and line not in keep]
    return gone[:SHOWN_LINES]


def provision(env: Env) -> None:
    from brain.skills import registry

    root = env.source
    wanted = block(root)
    if wanted is None:
        return
    for name in GUIDES:
        previous = fileio.read_text(root, name)
        if previous is None:
            fileio.write_new(root, name, wanted)
            continue
        above = owner_part(previous)
        if above is not None and previous[previous.find(MARKER) :] != wanted:
            _keep_copy(env, name, previous)  # the old block is replaced: keep the file first
        above = previous.rstrip() if above is None else above
        updated = (above + "\n\n" if above else "") + wanted
        if updated != previous:
            fileio.replace(root, name, updated)
    registry.sync(root)
    client_commands.provision(root)


def _keep_copy(env: Env, name: str, text: str) -> None:
    folder = env.settings.parent / "guide-backups"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    fileio.write_new(folder, f"{name}.{stamp}", text)
