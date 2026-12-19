"""Attribute unchanged sections to their last recorded author."""

import datetime as dt
from dataclasses import dataclass
from pathlib import Path

from brain.history.changelog import Change, FileChange, read_log
from brain.kernel.notes.body import headings
from brain.kernel.notes.note import Note


@dataclass(frozen=True)
class Attribution:
    text: str
    actor: str
    day: dt.date | None
    owner_text: bool = False


def sections(body: str) -> dict[tuple[str, int], str]:
    lines = body.splitlines()
    points = [("", 0), *((heading.text, heading.line) for heading in headings(body))]
    counts: dict[str, int] = {}
    result = {}
    for index, (name, start) in enumerate(points):
        end = points[index + 1][1] if index + 1 < len(points) else len(lines)
        text = "\n".join(lines[start:end]).strip()
        if text and (not name or "\n" in text):
            counts[name] = counts.get(name, 0) + 1
            result[name, counts[name]] = text
    return result


def note_sections(raw: str | None) -> dict[tuple[str, int], str]:
    return sections(Note.parse(raw).body) if raw is not None else {}


def recorded(root: Path) -> dict[str, dict[tuple[str, int], Attribution]]:
    ledger: dict[str, dict[tuple[str, int], Attribution]] = {}
    for change in read_log(root):
        actor = change.by
        if change.undoes:
            actor = "unknown"
        day = dt.datetime.fromisoformat(change.at).date()
        moves = _moved_ids(change)
        patches: list[tuple[str, dict[tuple[str, int], Attribution] | None]] = []
        for file in change.files:
            if not file.path.endswith(".md") or file.path.startswith("_brain/"):
                continue
            if file.after is None:
                patches.append((file.path, None))
                continue
            fresh = _attribute(ledger, change, file, file.after, moves, actor, day)
            patches.append((file.path, fresh))
        for path, patch in patches:
            if patch is None:
                ledger.pop(path, None)
            else:
                ledger[path] = patch
    return ledger


def _moved_ids(change: Change) -> dict[str, str]:
    """The note IDs a change removed, mapped to the path each one left."""
    moves: dict[str, str] = {}
    for file in change.files:
        if file.after is None and file.before is not None:
            note = Note.parse(file.before)
            if note.frontmatter_error is None and (key := note.get("id")) and isinstance(key, str):
                moves[key] = file.path
    return moves


def _attribute(
    ledger: dict[str, dict[tuple[str, int], Attribution]],
    change: Change,
    file: FileChange,
    after: str,
    moves: dict[str, str],
    actor: str,
    day: dt.date,
) -> dict[tuple[str, int], Attribution]:
    """Attribute each section of one written file, keeping known authors of unchanged text."""
    note = Note.parse(after)
    previous_path = (
        moves.get(note.get("id"), file.path)
        if note.frontmatter_error is None and (isinstance(note.get("id"), str))
        else file.path
    )
    old = ledger.get(previous_path, {})
    prior = note_sections(file.before)
    fresh: dict[tuple[str, int], Attribution] = {}
    for key, body in sections(note.body).items():
        known = old.get(key)
        if known is not None and known.text == body:
            fresh[key] = known
        elif prior.get(key) == body or previous_path != file.path or change.op == "rename":
            fresh[key] = Attribution(body, "unknown", None)
        else:
            personal = actor in {"owner", "owner:obsidian"}
            fresh[key] = Attribution(
                body,
                actor,
                day,
                personal and (key not in prior or bool(known and known.owner_text)),
            )
    return fresh


def current(body: str, previous: dict[tuple[str, int], Attribution]) -> list[Attribution]:
    result = []
    for key, text in sections(body).items():
        entry = previous.get(key)
        result.append(entry if entry and entry.text == text else Attribution(text, "unknown", None))
    return result
