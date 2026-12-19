"""Golden record of how request context reaches writes, captured before and after P5.

The policy golden (``capture_policy.py``) sets the role and session state itself, so it cannot
see a command that forgets to pass them on. These cases go through the command pipeline:

* every write command under plain, persistent, role, draft, paused and owner sessions, with
  what was applied or proposed and the details stamped on the change or proposal;
* chat confirmation from another session and after a role change;
* consent-executed commands (a chat action and grouped review approval) and their log stamps;
* an operations plan and run, with each action's mode and stamped identifiers.

Identifiers, digests and times are replaced by placeholders so runs compare exactly.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

AI = "ai:test"
IDEA = "Test the smallest version first"
VOLATILE = (
    (re.compile(r"\bp_[0-9A-Z]{26}\b"), "<proposal>"),
    (re.compile(r"\bcap_[0-9a-f]{20}\b"), "<capture>"),
    (re.compile(r"\bc_[0-9A-Z]{26}\b"), "<change>"),
    (re.compile(r"\bo_[0-9a-f]{32}\b"), "<operation>"),
    (re.compile(r"\ba_[0-9a-f]{32}\b"), "<action>"),
    (re.compile(r"\b[0-9a-f]{64}\b"), "<sha>"),
    (re.compile(r"\b[0-9a-f]{32}\b"), "<hex>"),
    (re.compile(r"\b[0-9A-HJKMNP-TV-Z]{26}\b"), "<ulid>"),
    (re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d+)?)?([+-]\d\d:\d\d|Z)?"), "<time>"),
    (re.compile(r"\b\d{8}-\d{6}\b"), "<stamp>"),
)


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, str):
        for pattern, placeholder in VOLATILE:
            value = pattern.sub(placeholder, value)
    return value


def _stamps(root: Path, result: dict[str, Any]) -> dict[str, Any]:
    """The details stamped on what the command left behind: a change or a proposal."""
    from brain.history.changelog import read_log
    from brain.write import queue

    found: dict[str, Any] = {}
    if result.get("change_id"):
        change = next((c for c in read_log(root) if c.id == result["change_id"]), None)
        if change is not None:
            found["change"] = {"op": change.op, "by": change.by, "details": change.details}
    data = result.get("data")
    proposal_id = data.get("proposal_id") if isinstance(data, dict) else None
    if proposal_id:
        proposal = queue.get(root, proposal_id)
        if proposal is not None:
            details = dict(proposal.details)
            found["proposal"] = {"op": proposal.op, "details": details}
    return found


def _record(root: Path, label: str, result: dict[str, Any]) -> dict[str, Any]:
    data = result.get("data")
    summary = {
        key: data.get(key)
        for key in ("applied", "changed", "mode", "status", "review_complete")
        if isinstance(data, dict) and key in data
    }
    return _clean(
        {
            "label": label,
            "ok": result["ok"],
            "errors": [(e["code"], e["message"]) for e in result["errors"]],
            "summary": summary,
            "stamps": _stamps(root, result),
        }
    )


SESSIONS: dict[str, dict[str, Any]] = {
    "plain": {},
    "persistent": {"persistent": True},
    "archivist": {"persistent": True, "role": "archivist"},
    "guardian": {"persistent": True, "role": "guardian"},
    "draft": {"persistent": True, "permission_draft": True},
    "paused": {"persistent": True, "permission_paused": True},
    "task": {"persistent": True, "permission_task": "t1", "permission_purpose": "planning"},
}


def _commands(n: int) -> list[tuple[str, dict[str, Any]]]:
    idea = {"type": "idea", "title": f"Context idea {n}", "statement": "Small steps."}
    value = {"type": "value", "title": f"Context value {n}", "statement": "Care."}
    return [
        ("write", {"content": idea}),
        ("write", {"content": value}),
        ("append", {"ref": IDEA, "heading": "Notes", "text": f"Note {n}."}),
        ("update_field", {"ref": IDEA, "name": "tags", "value": [f"t{n}"]}),
        ("update_section", {"ref": IDEA, "heading": "Notes", "text": f"Section {n}."}),
        ("capture", {"records": [{**idea, "title": f"Captured {n}"}]}),
        ("rename", {"ref": f"Context idea {n}", "new_title": f"Renamed idea {n}"}),
    ]


def _grid(root: Path) -> list[dict[str, Any]]:
    from brain.app.bus import dispatch
    from brain.app.session import Session

    out = []
    for n, (kind, options) in enumerate([*SESSIONS.items(), ("owner", {})]):
        actor = "owner" if kind == "owner" else AI
        session = Session(root, actor, **options)
        session.started = True
        dispatch(session, "read", {"ref": IDEA, "depth": "full"})
        for name, arguments in _commands(n):
            result = dispatch(session, name, dict(arguments))
            out.append(
                _record(
                    root, f"{kind} {name} {arguments.get('content', {}).get('type', '')}", result
                )
            )
    return out


def _confirmations(root: Path) -> list[dict[str, Any]]:
    from brain.app.bus import dispatch
    from brain.app.session import Session

    first = Session(root, AI, persistent=True, started=True)
    other = Session(root, AI, persistent=True, started=True)
    out = []
    written = dispatch(
        first, "write", {"content": {"type": "value", "title": "Confirm me", "statement": "s"}}
    )
    proposal_id = written["data"]["proposal_id"]
    digest = dispatch(first, "permissions explain", {"proposal_id": proposal_id})["data"]["digest"]
    confirm = {"proposal_id": proposal_id, "expected_digest": digest, "confirmation": "yes"}
    out.append(
        _record(
            root, "confirm from another session", dispatch(other, "review confirm", dict(confirm))
        )
    )
    first.role = "archivist"
    out.append(
        _record(root, "confirm after role change", dispatch(first, "review confirm", dict(confirm)))
    )
    first.role = None
    out.append(
        _record(
            root, "confirm in original session", dispatch(first, "review confirm", dict(confirm))
        )
    )
    renewed = dispatch(
        first, "write", {"content": {"type": "value", "title": "Renew me", "statement": "s"}}
    )
    out.append(
        _record(
            root,
            "renew",
            dispatch(first, "review renew", {"proposal_id": renewed["data"]["proposal_id"]}),
        )
    )
    return out


def _consent(root: Path) -> list[dict[str, Any]]:
    from brain.app.bus import dispatch
    from brain.app.session import Session
    from brain.write import queue

    session = Session(root, AI, persistent=True, started=True)
    out = []
    preview = dispatch(session, "fix_ids", {})
    out.append(_record(root, "fix_ids preview", preview))
    data = preview["data"] or {}
    decided = dispatch(
        session,
        "action decide",
        {
            "action_id": data.get("id", ""),
            "expected_digest": data.get("digest", ""),
            "choice": "approve",
            "confirmation": "Yes, go ahead.",
        },
    )
    out.append(_record(root, "fix_ids approved in chat", decided))
    two = [{"type": "value", "title": f"Grouped {n}", "statement": "s"} for n in (1, 2)]
    captured = dispatch(session, "capture", {"records": two})
    out.append(_record(root, "grouped capture", captured))
    captured_id = (captured["data"] or {}).get("proposal_id") if captured["ok"] else None
    target = queue.get(root, captured_id) if captured_id else None
    if target is not None:
        groups = queue.groups(root, target)
        explained = dispatch(session, "permissions explain", {"proposal_id": target.id})
        decided = dispatch(
            session,
            "review decide",
            {
                "proposal_id": target.id,
                "expected_digest": explained["data"]["digest"],
                "choice": "approve",
                "confirmation": "Yes, the first one.",
                "groups": [groups[0]["id"]] if groups else [],
            },
        )
        out.append(_record(root, "approve one group in chat", decided))
        children = decided["data"] if isinstance(decided["data"], list) else []
        for child in children:
            proposal = queue.get(root, child["id"]) if isinstance(child, dict) else None
            if proposal is not None and proposal.change_id:
                out.append(
                    _record(
                        root,
                        "group child",
                        {"ok": True, "errors": [], "data": {}, "change_id": proposal.change_id},
                    )
                )
    return out


def _operations(root: Path) -> list[dict[str, Any]]:
    from brain.app.bus import dispatch
    from brain.app.session import Session

    session = Session(root, AI, persistent=True, started=True)
    actions = [
        {
            "id": "first",
            "command": "write",
            "arguments": {"content": {"type": "idea", "title": "Planned idea", "statement": "s"}},
        },
        {
            "id": "second",
            "command": "append",
            "depends_on": ["first"],
            "arguments": {"ref": "Planned idea", "heading": "Notes", "text": "Planned note."},
        },
        {
            "id": "third",
            "command": "write",
            "arguments": {"content": {"type": "value", "title": "Planned value", "statement": "s"}},
        },
    ]
    planned = dispatch(
        session,
        "operations plan",
        {"actions": actions, "title": "Context task", "method": "Write, then note."},
    )
    out = [_record(root, "operations plan", planned), _clean({"plan": planned["data"]})]
    data = planned["data"] or {}
    ran = dispatch(
        session,
        "operations run",
        {"operation_id": data.get("id", ""), "expected_digest": data.get("manifest_digest", "")},
    )
    out.append(_record(root, "operations run", ran))
    out.append(_clean({"run": ran["data"]}))
    from brain.history.changelog import read_log

    stamped = [
        {"op": c.op, "details": c.details} for c in read_log(root) if c.details.get("operation_id")
    ]
    out.append(_clean({"operation changes": stamped}))
    return out


def _seed(root: Path) -> None:
    from brain.app.bus import dispatch
    from brain.app.session import Session

    idea = {"type": "idea", "title": IDEA, "statement": "Find problems early."}
    dispatch(Session(root, "owner"), "write", {"content": idea})
    broken = root / "06 Notes/Ideas/Missing id.md"
    broken.write_text("---\ntype: idea\ntitle: Missing id\nstatement: s\n---\n", "utf-8")


def capture(vault: Path) -> dict[str, Any]:
    _seed(vault)
    return {
        "grid": _grid(vault),
        "confirmations": _confirmations(vault),
        "consent": _consent(vault),
        "operations": _operations(vault),
    }
