"""Capture today's onboarding behaviour as reference data before the onboarding expansions.

Writes ``onboarding.json`` into the output folder (default ``reference/``):

* ``items``: every recipe item in order, with its id, section, required flag and rule.
* ``quick and revisit``: the quick track to ``ready``, then reopening a section.
* ``imports``: LinkedIn, "about me" and vault-note imports in an adopted vault, with refusals.
* ``steps``: a scripted walk through onboarding in a new vault: the CV choice, records that
  answer items, declines, refused requests (out of scope, required, too early), finishing and
  what is refused afterwards. Each step records the command's answer, a short progress summary
  (status, counts, next and pending item ids) and the gate stage.

It runs in a temporary vault with the installation settings and machine effects replaced (the
sandbox from ``capture_setup.py``), so it never touches this machine, the owner's vault or this
checkout. Run with ``uv run python tools/capture_onboarding.py [--out FOLDER]``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from capture_setup import PASSWORD, _clean, _outcome, _sandbox  # noqa: E402

# Values that differ on every run: record ids, change ids, proposal ids, times and digests.
VOLATILE = (
    (r"(?<![0-9A-Za-z])[0-9A-HJKMNP-TV-Z]{26}(?![0-9A-Za-z])", "<ulid>"),
    (r"\b(a|c|p|s)_[0-9a-f]{32}\b", r"\1_<uuid>"),
    (r"\b[0-9a-f]{64}\b", "<sha256>"),
    (r"\b[0-9a-f]{32}\b", "<uuid>"),
    (r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?", "<time>"),
    (r"\b\d{4}-\d{2}-\d{2}\b", "<date>"),
)


def _stable(value: Any, temp: Path) -> Any:
    text = json.dumps(_clean(value, temp), sort_keys=True, default=str)
    for pattern, label in VOLATILE:
        text = re.sub(pattern, label, text)
    return json.loads(text)


def capture_items() -> list[dict[str, Any]]:
    from brain.onboarding import recipe

    return [
        {
            "id": item.id,
            "section": number,
            "name": section.name,
            "what": item.what,
            "why": item.why,
            "required": item.required,
        }
        for number, section in enumerate(recipe.load().sections, 1)
        for item in section.items
    ]


def _script() -> list[tuple[str, str, dict[str, Any]]]:
    def record(**fields: Any) -> dict[str, Any]:
        return {"content": fields}

    ai, owner = "ai:test", "owner"
    return [
        (ai, "onboarding", {}),
        (ai, "onboarding_submit", record(type="idea", title="Off topic", statement="x")),
        (ai, "onboarding_cv", {"decision": "declined"}),
        (ai, "onboarding", {}),
        (owner, "onboarding_decide", {"item": "profile:pronouns", "decision": "declined"}),
        (owner, "onboarding_decide", {"item": "profile:timezone", "decision": "declined"}),
        (owner, "onboarding_decide", {"item": "value:statement", "decision": "confirmed"}),
        (owner, "onboarding_decide", {"item": "no:such", "decision": "declined"}),
        (ai, "onboarding_decide", {"item": "profile:languages", "decision": "declined"}),
        (ai, "onboarding_finish", {}),
        (
            ai,
            "onboarding_submit",
            record(type="value", title="Honesty", statement="I tell the truth kindly."),
        ),
        (
            ai,
            "onboarding_submit",
            record(type="aspiration", title="Steady", statement="Become calm and focused."),
        ),
        (ai, "onboarding_privacy", {"profile": "standard"}),
        (owner, "onboarding_privacy", {"profile": "standard"}),
        (owner, "onboarding_decide", {"item": "file:_brain/privacy.yaml", "decision": "confirmed"}),
        (owner, "onboarding_decide", {"item": "file:_brain/dial.yaml", "decision": "confirmed"}),
        (ai, "onboarding", {}),
    ]


def _summary(session: Any) -> dict[str, Any]:
    from brain.onboarding import checklist, gate

    with session.indexing() as index:
        state = gate.status(session.root, index=index)
        progress = checklist.progress(index, session.registry)
    return {
        "stage": state.get("stage"),
        "ready": state.get("ready"),
        "status": progress["status"],
        "complete": progress["complete"],
        "total": progress["total"],
        "next": [row["id"] for row in progress["next"]],
        "pending": [row["id"] for row in progress["pending"]],
    }


def capture_steps(temp: Path) -> dict[str, Any]:
    from brain.app.bus import dispatch
    from brain.app.session import Session
    from brain.onboarding import choices, vault
    from brain.onboarding.checklist import progress
    from brain.onboarding.setup import binding
    from brain.onboarding.setup.env import Env

    with _sandbox(temp / "onboarding"):
        root = temp / "onboarding-vault"
        vault.create(root, vault.TEMPLATE_ROOT, "Reference Owner", PASSWORD)
        binding.bind(Env.current(), root)
        choices.save_decision(root, "opened", "confirmed")
        sessions = {actor: Session(root, actor, persistent=True) for actor in ("ai:test", "owner")}
        steps: list[dict[str, Any]] = []
        for actor, name, arguments in _script():
            session = sessions[actor]
            answer = _outcome(lambda s=session, n=name, a=arguments: dispatch(s, n, a))
            steps.append(
                {
                    "actor": actor,
                    "command": name,
                    "arguments": arguments,
                    "answer": answer,
                    "after": _summary(session),
                }
            )
        # Resolve every remaining item the way an owner would, then finish.
        owner = sessions["owner"]
        with owner.indexing() as index:
            pending = progress(index, owner.registry)["pending"]
        for row in pending:
            if not row["required"]:
                choices.save_decision(root, row["id"], "declined")
        resolved = _summary(owner)
    return {
        "steps": steps,
        "optional declined": resolved,
        "quick and revisit": _quick(temp),
        "imports": _imports(temp),
    }


def _quick_script() -> list[tuple[str, str, dict[str, Any]]]:
    """Quick track, the required answers, finishing, then reopening a section."""
    from brain.agency.safeguards import FEATURES

    ai, owner = "ai:test", "owner"

    def answer(**fields: Any) -> tuple[str, str, dict[str, Any]]:
        return (owner, "onboarding_submit", {"content": fields})

    return [
        (ai, "onboarding_cv", {"decision": "declined"}),
        (ai, "onboarding_track", {"track": "quick"}),
        (owner, "onboarding_track", {"track": "quick"}),
        answer(type="value", title="Honesty", statement="I tell the truth kindly."),
        answer(type="aspiration", title="Steady", statement="Become calm."),
        answer(
            type="profile",
            title="Reference Owner",
            name="Reference Owner",
            preferred_name="Ref",
            timezone="Asia/Karachi",
        ),
        answer(
            type="constitution", title="Constitution", red_lines=["Never share my health notes."]
        ),
        answer(
            type="note",
            title="AI boundaries",
            tags=["ai-boundaries"],
            statement="Routine filing may be delegated.",
        ),
        (owner, "onboarding_privacy", {"profile": "standard"}),
        (owner, "onboarding_decide", {"item": "file:_brain/privacy.yaml", "decision": "confirmed"}),
        (owner, "dial set", {"mode": "balanced", "critic": "gentle", "disagree": "important"}),
        (owner, "onboarding_decide", {"item": "file:_brain/dial.yaml", "decision": "confirmed"}),
        *((owner, "self setup", {"feature": name, "disable": True}) for name in FEATURES),
        (owner, "onboarding_decide", {"item": "self setup:choices", "decision": "confirmed"}),
        (owner, "onboarding_track", {"track": "full"}),
        (owner, "onboarding_track", {"track": "quick"}),
        (ai, "onboarding_decide", {"item": "preset:choice", "decision": "confirmed"}),
        (owner, "onboarding_decide", {"item": "preset:choice", "decision": "confirmed"}),
        (owner, "onboarding_finish", {}),
        (owner, "onboarding_track", {"track": "full"}),
        (ai, "onboarding_revisit", {"section": "nope"}),
        (ai, "onboarding_revisit", {"section": "goals"}),
        (
            ai,
            "onboarding_submit",
            {
                "content": {
                    "type": "goal",
                    "title": "Run 5k",
                    "horizon": "3m",
                    "measure": "5k under 30 minutes",
                    "statement": "Run 5k",
                }
            },
        ),
        (
            ai,
            "onboarding_submit",
            {"content": {"type": "value", "title": "Other", "statement": "x"}},
        ),
        (owner, "onboarding_decide", {"item": "goal:horizon+measure:1y", "decision": "declined"}),
        (ai, "onboarding", {}),
        (ai, "onboarding_revisit", {"section": "goals", "done": True}),
    ]


def _quick(temp: Path) -> list[dict[str, Any]]:
    from brain.app.bus import dispatch
    from brain.app.session import Session
    from brain.onboarding import choices, vault
    from brain.onboarding.setup import binding
    from brain.onboarding.setup.env import Env

    with _sandbox(temp / "quick"):
        root = temp / "quick-vault"
        vault.create(root, vault.TEMPLATE_ROOT, "Reference Owner", PASSWORD)
        binding.bind(Env.current(), root)
        choices.save_decision(root, "opened", "confirmed")
        sessions = {actor: Session(root, actor, persistent=True) for actor in ("ai:test", "owner")}
        steps = []
        for actor, name, arguments in _quick_script():
            session = sessions[actor]
            answer = _outcome(lambda s=session, n=name, a=arguments: dispatch(s, n, a))
            after = _summary(session)
            with session.indexing() as index:
                from brain.onboarding.checklist import progress

                state = progress(index, session.registry)
            after |= {
                "track": state["track"],
                "revisiting": [(row["id"], row["state"]) for row in state["revisiting"]],
            }
            steps.append(
                {
                    "actor": actor,
                    "command": name,
                    "arguments": arguments,
                    "answer": answer,
                    "after": after,
                }
            )
        return steps


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "reference")
    out = parser.parse_args().out
    with tempfile.TemporaryDirectory(prefix="unibrain-reference-") as name:
        temp = Path(name).resolve()
        data = _stable({"items": capture_items(), **capture_steps(temp)}, temp)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "onboarding.json"
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    print(f"wrote {path}")


def _import_script() -> list[dict[str, Any]]:
    linkedin = "Profile.csv\nFirst Name,Last Name\nRef,Owner\nSkills.csv\nName\nPython\n"
    about = "My name is Ref Owner. I care most about honesty. Please call me Ref."
    skill = {"type": "skill", "title": "Python", "level": 4}
    return [
        {
            "kind": "linkedin",
            "source_name": "export",
            "source_text": linkedin,
            "records": [skill],
            "excerpts": ["Python"],
        },
        {
            "kind": "linkedin",
            "source_name": "export",
            "source_text": linkedin,
            "records": [{"type": "skill", "title": "Rust", "level": 2}],
            "excerpts": ["Rust"],
        },
        {
            "kind": "about-me",
            "source_name": "In my words",
            "source_text": about,
            "records": [{"type": "constitution", "title": "C", "red_lines": ["x"]}],
            "excerpts": ["honesty"],
        },
        {
            "kind": "about-me",
            "source_name": "In my words",
            "source_text": about,
            "records": [{"type": "value", "title": "Honesty", "statement": "Honesty first."}],
            "excerpts": ["I care most about honesty."],
        },
        {
            "kind": "about-me",
            "source_name": "In my words",
            "source_text": about,
            "records": [{"type": "preference", "title": "Ref", "domain": "communication"}],
            "excerpts": ["Please call me Ref."],
        },
        {
            "kind": "linkedin",
            "source_name": "export",
            "source_text": linkedin,
            "records": [{"type": "organization", "title": "Acme"}],
            "excerpts": ["Ref,Owner"],
        },
        {
            "kind": "vault-notes",
            "source_name": "People",
            "notes": ["People/Sara.md"],
            "records": [{"type": "person", "title": "Sara", "relationship": "sister"}],
            "excerpts": ["Sara is my sister"],
        },
        {
            "kind": "vault-notes",
            "source_name": "Private",
            "notes": ["Private.md"],
            "records": [{"type": "person", "title": "Sam", "relationship": "friend"}],
            "excerpts": ["Sam"],
        },
    ]


def _imports(temp: Path) -> dict[str, Any]:
    from brain.app.bus import dispatch
    from brain.app.session import Session
    from brain.onboarding import choices, vault
    from brain.onboarding.setup import binding
    from brain.onboarding.setup.env import Env

    with _sandbox(temp / "imports"):
        root = temp / "imports-vault"
        (root / ".obsidian").mkdir(parents=True)
        (root / "People").mkdir()
        (root / "People/Sara.md").write_text("# Sara\n\nSara is my sister; we talk on Sundays.\n")
        (root / "Private.md").write_text("---\nsensitivity: confidential\n---\nSam visited.\n")
        vault.adopt(root, vault.TEMPLATE_ROOT, "Reference Owner", PASSWORD)
        binding.bind(Env.current(), root)
        choices.save_decision(root, "opened", "confirmed")
        session = Session(root, "ai:test", persistent=True)
        dispatch(session, "onboarding_cv", {"decision": "declined"})
        steps = [
            {
                "arguments": arguments,
                "answer": _outcome(lambda a=arguments: dispatch(session, "onboarding_import", a)),
            }
            for arguments in _import_script()
        ]
        made = {
            path.relative_to(root).as_posix(): path.read_text()
            for path in sorted(root.rglob("*.md"))
            if "evidence: " in path.read_text() and path.relative_to(root).parts[0] != "_brain"
        }
        sources = sorted(
            path.relative_to(root).as_posix()
            for path in root.rglob("*.md")
            if "\ntype: source\n" in path.read_text() and "_brain" not in path.parts
        )
        return {"steps": steps, "records": made, "sources": sources, "after": _summary(session)}


if __name__ == "__main__":
    main()
