"""Golden record of write-policy outcomes, captured before and after the P4 rule chain.

Every scenario runs against a throwaway vault and records what ``assess`` returned (or the
refusal it raised, plus the details it mutated) and what ``submit`` would do under the operation
planner's preview: apply automatically, ask in chat, or refuse. The grid covers type, operation,
autonomy and privacy for an AI client; hand-written cases cover roles, delegation, red lines,
schema breaks, renames, safeguards, the CV intake, draft or paused sessions and scoped grants.
"""

from __future__ import annotations

import copy
import itertools
from pathlib import Path
from typing import Any

from brain.index.store import Index

AI = "ai:test"
GRID_OPS = ("create", "update_field", "append", "link", "transition", "delete", "rename")
GRID_OPS += ("capture", "resolve")
FUTURE = "2099-01-01"
EVIDENCE = ["[[Coffee helps]]", "[[Tea calms]]", "[[Walks help]]"]
CONSTITUTION = {
    "r_task_delete": {"clause": "Tasks are never deleted.", "operation": "delete", "type": "task"},
    "r_status": {
        "clause": "Only by hand.",
        "operation": "update_field",
        "type": "task",
        "field": "status",
        "actor": "all",
    },
    "r_health": {"clause": "Hands off health.", "operation": "transition", "area": "health"},
}


def _text(fields: dict[str, Any] | None, body: str = "") -> str | None:
    if fields is None:
        return None
    from brain.kernel.notes.note import Note

    note = Note.parse("---\n---\n" + body)
    if "type" in fields:
        # A stable, valid ULID per title, so records pass schema checks in every run.
        digits = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
        seed = sum(map(ord, str(fields.get("title", "")))) * 7919
        suffix = "".join(digits[(seed >> (i % 16)) % 32] for i in range(16))
        fields = {"id": "01KDVDNA00" + suffix, "created": "2026-01-01T00:00"} | fields
        if fields["type"] == "task":
            fields = {"status": "todo"} | fields
    for key, value in fields.items():
        note.set(key, value)
    return note.render()


def _write(root: Path, path: str, fields: dict[str, Any], body: str = "") -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_text(fields, body) or "", encoding="utf-8")


def _settings(root: Path, settings: dict[str, Any]) -> None:
    import json

    defaults = {
        "autonomy": {"level": "field"},
        "privacy": {"profile": "open"},
        "delegation": {"promotion_after": 5, "areas": {}},
        "permissions": {"version": 1, "expires_minutes": 30, "grants": []},
    }
    for name, value in (defaults | settings).items():
        (root / f"_brain/{name}.yaml").write_text(json.dumps(value) + "\n", encoding="utf-8")


def _seed(root: Path) -> None:
    _write(root, "Areas/Health.md", {"type": "area", "title": "Health"})
    _write(root, "Projects/Run.md", {"type": "project", "title": "Run", "area": "[[Health]]"})
    _write(
        root,
        "Claims/Coffee helps.md",
        {"type": "claim", "title": "Coffee helps", "statement": "s", "epistemic_status": "belief"},
    )
    for title in ("Tea calms", "Walks help"):
        claim = {"type": "claim", "title": title, "statement": "s", "epistemic_status": "belief"}
        _write(root, f"Claims/{title}.md", claim)
    _write(
        root,
        "Constitution.md",
        {"type": "constitution", "title": "Constitution", "policy_rules": CONSTITUTION},
    )
    _write(
        root,
        "Roles/Scribe.md",
        {
            "type": "role",
            "title": "Scribe",
            "charter": "Write things down.",
            "allowed_ops": ["create", "update_field", "append"],
            "delegation_level": 4,
            "delegation": {"health": {"append": 5}},
        },
    )


def _base(kind: str) -> dict[str, Any]:
    return {"type": kind, "title": f"A {kind}", "tags": ["x"]}


def _grid() -> list[dict[str, Any]]:
    from brain.kernel.types.resolve import load_registry
    from brain.onboarding.vault import TEMPLATE_ROOT

    names = sorted(load_registry(TEMPLATE_ROOT).types)
    cases = []
    for kind, op, autonomy, privacy in itertools.product(
        names, GRID_OPS, ("review", "field"), ("open", "strict")
    ):
        before = _base(kind)
        cases.append(
            {
                "name": f"grid {kind} {op} {autonomy} {privacy}",
                "op": op,
                "typedef": kind,
                "settings": {"autonomy": {"level": autonomy}, "privacy": {"profile": privacy}},
                "files": [(f"Notes/A {kind}.md", before, before | {"tags": ["x", "y"]})],
                "submit": op in {"create", "update_field", "delete"},
            }
        )
    return cases


def _idea(**extra: Any) -> dict[str, Any]:
    return {"type": "idea", "title": "Idea", "statement": "s"} | extra


def _change(before: dict[str, Any] | None, after: dict[str, Any] | None, path: str = "") -> Any:
    return (path or "Notes/Idea.md", before, after)


def _levels(n: int, op: str = "*") -> dict[str, Any]:
    return {"delegation": {"promotion_after": 5, "areas": {"health": {op: n}}}}


def _hand() -> list[dict[str, Any]]:
    in_health = _idea(project="[[Run]]")
    pattern = {
        "type": "pattern",
        "title": "P",
        "statement": "s",
        "evidence": EVIDENCE,
        "confidence": 0.4,
        "expires": FUTURE,
        "status": "hypothesis",
    }
    portrait = {
        "type": "portrait",
        "title": "Q",
        "statement": "Walks daily.",
        "evidence": EVIDENCE,
        "confidence": 0.4,
        "review_by": FUTURE,
        "status": "proposed",
    }
    claim = {"type": "claim", "title": "Tea", "statement": "s", "epistemic_status": "belief"}
    profile = {"type": "profile", "title": "Me", "name": "Me", "sensitivity": "personal"}
    grant = {
        "id": "g1",
        "actor": AI,
        "kind": "standing",
        "types": ["idea"],
        "operations": ["update_field", "append"],
        "paths": ["Notes/"],
        "expires_at": "2099-01-01T00:00:00+00:00",
        "max_uses": 10,
        "max_files": 10,
    }
    grants = {"permissions": {"version": 1, "expires_minutes": 30, "grants": [grant]}}
    cases: list[dict[str, Any]] = [
        {"name": "owner create idea", "by": "owner", "files": [_change(None, _idea())]},
        {
            "name": "import create value",
            "by": "import:x",
            "typedef": "value",
            "files": [_change(None, {"type": "value", "title": "V", "statement": "s"})],
        },
        {"name": "ai create idea", "files": [_change(None, _idea())]},
        {
            "name": "ai create invalid idea",
            "files": [_change(None, {"type": "idea", "title": "I"})],
        },
        {"name": "ai unknown type", "files": [_change(None, {"type": "nope", "title": "N"})]},
        {"name": "ai untyped note", "files": [_change(None, {"title": "Loose"})]},
        {
            "name": "ai untyped rename",
            "op": "rename",
            "files": [_change({"title": "Loose"}, {"title": "Looser"})],
        },
        {"name": "ai non-md file", "files": [("_brain/x.yaml", None, None)], "raw": "a: 1\n"},
        {
            "name": "ai restricted rename",
            "op": "rename",
            "files": [
                _change(
                    _idea(sensitivity="confidential"),
                    _idea(sensitivity="confidential", title="Idea 2"),
                )
            ],
        },
        {
            "name": "ai use-limited rename",
            "op": "rename",
            "files": [
                _change(_idea(use_limits=["no-ai"]), _idea(use_limits=["no-ai"], title="I2"))
            ],
        },
        {
            "name": "ai sensitivity change",
            "op": "update_field",
            "details": {"field": "sensitivity"},
            "files": [_change(_idea(), _idea(sensitivity="public"))],
        },
        {
            "name": "ai claim contradicts",
            "op": "update_field",
            "files": [_change(claim, claim | {"contradicts": ["[[Coffee helps]]"]}, "Claims/T.md")],
        },
        {
            "name": "ai area rename",
            "op": "rename",
            "files": [
                _change(
                    {"type": "area", "title": "Sleep"},
                    {"type": "area", "title": "Rest"},
                    "Areas/Sleep.md",
                )
            ],
        },
        {
            "name": "ai area title field",
            "op": "update_field",
            "details": {"field": "title"},
            "files": [
                _change(
                    {"type": "area", "title": "Sleep"},
                    {"type": "area", "title": "Rest"},
                    "Areas/Sleep.md",
                )
            ],
        },
        {
            "name": "red line ai task delete",
            "op": "delete",
            "typedef": "task",
            "files": [_change({"type": "task", "title": "T"}, None, "Tasks/T.md")],
        },
        {
            "name": "red line owner task delete",
            "by": "owner",
            "op": "delete",
            "typedef": "task",
            "files": [_change({"type": "task", "title": "T"}, None, "Tasks/T.md")],
        },
        {
            "name": "red line owner status",
            "by": "owner",
            "op": "update_field",
            "details": {"field": "status"},
            "files": [
                _change(
                    {"type": "task", "title": "T"},
                    {"type": "task", "title": "T", "status": "done"},
                    "Tasks/T.md",
                )
            ],
        },
        {
            "name": "red line area transition",
            "op": "transition",
            "files": [_change(in_health, in_health)],
        },
        {
            "name": "red line alias capture",
            "op": "capture",
            "files": [_change(None, {"type": "task", "title": "T2"}, "Tasks/T2.md")],
        },
        {
            "name": "two refusals schema first",
            "op": "transition",
            "files": [
                _change(None, {"type": "nope", "title": "N"}, "Notes/N.md"),
                _change(in_health, in_health),
            ],
        },
        {
            "name": "two refusals red line first",
            "op": "transition",
            "files": [
                _change(in_health, in_health),
                _change(None, {"type": "nope", "title": "N"}, "Notes/N.md"),
            ],
        },
        {
            "name": "pattern starts confirmed",
            "typedef": "pattern",
            "files": [_change(None, pattern | {"status": "named"}, "Patterns/P.md")],
        },
        {
            "name": "owner pattern starts confirmed",
            "by": "owner",
            "typedef": "pattern",
            "files": [_change(None, pattern | {"status": "named"}, "Patterns/P.md")],
        },
        {
            "name": "owner pattern no typedef",
            "by": "owner",
            "files": [_change(None, pattern | {"status": "named"}, "Patterns/P.md")],
        },
        {
            "name": "ai pattern hypothesis",
            "typedef": "pattern",
            "files": [_change(None, pattern, "Patterns/P.md")],
        },
        {
            "name": "ai pattern named by owner",
            "op": "update_field",
            "typedef": "pattern",
            "files": [_change(pattern, pattern | {"named_by_owner": True}, "Patterns/P.md")],
        },
        {
            "name": "ai portrait label",
            "typedef": "portrait",
            "files": [_change(None, portrait | {"statement": "You are lazy."}, "Portraits/Q.md")],
        },
        {
            "name": "ai portrait standing",
            "op": "update_field",
            "typedef": "portrait",
            "files": [_change(portrait, portrait | {"status": "standing"}, "Portraits/Q.md")],
        },
        {
            "name": "strict person",
            "settings": {"privacy": {"profile": "strict"}},
            "typedef": "person",
            "files": [_change(None, {"type": "person", "title": "Ada"}, "People/Ada.md")],
        },
        {
            "name": "cv fact field",
            "op": "capture",
            "typedef": "profile",
            "details": {"cv_intake": True, "cv_evidence": {"Profile/Me.md": "Me"}},
            "files": [_change(None, profile, "Profile/Me.md")],
        },
        {
            "name": "cv fact review",
            "op": "capture",
            "typedef": "profile",
            "settings": {"autonomy": {"level": "review"}},
            "details": {"cv_intake": True, "cv_evidence": {"Profile/Me.md": "Me"}},
            "files": [_change(None, profile, "Profile/Me.md")],
        },
        {
            "name": "cv fact extra field",
            "op": "capture",
            "typedef": "profile",
            "details": {"cv_intake": True, "cv_evidence": {"Profile/Me.md": "Me"}},
            "files": [_change(None, profile | {"pronouns": "they"}, "Profile/Me.md")],
        },
        {
            "name": "cv fact confidential",
            "op": "capture",
            "typedef": "profile",
            "details": {"cv_intake": True, "cv_evidence": {"Profile/Me.md": "Me"}},
            "files": [_change(None, profile | {"sensitivity": "confidential"}, "Profile/Me.md")],
        },
        {
            "name": "draft forces review",
            "runtime": {"draft": True},
            "files": [_change(_idea(), _idea(tags=["y"]))],
            "op": "update_field",
        },
        {
            "name": "paused forces review",
            "runtime": {"paused": True},
            "files": [_change(_idea(), _idea(tags=["y"]))],
            "op": "update_field",
        },
        {
            "name": "force review flag",
            "force_review": True,
            "files": [_change(_idea(), _idea(tags=["y"]))],
            "op": "update_field",
        },
        {
            "name": "grant lowers delegation review",
            "op": "update_field",
            "settings": grants | {"delegation": {"areas": {"*": {"*": 3}}}},
            "files": [_change(_idea(), _idea(tags=["y"]))],
        },
        {
            "name": "grant ignored when draft",
            "op": "update_field",
            "runtime": {"draft": True},
            "settings": grants | {"delegation": {"areas": {"*": {"*": 3}}}},
            "files": [_change(_idea(), _idea(tags=["y"]))],
        },
        {
            "name": "grant wrong op",
            "op": "delete",
            "settings": grants,
            "files": [_change(_idea(), None)],
        },
        {
            "name": "grant blocked by review reasons",
            "op": "update_field",
            "typedef": "pattern",
            "settings": grants | {"delegation": {"areas": {"*": {"*": 3}}}},
            "files": [_change(pattern, pattern | {"named_by_owner": True}, "Notes/P.md")],
        },
        {
            "name": "critic against claim",
            "role": "critic",
            "files": [
                _change(
                    None,
                    claim | {"stance": "against", "challenges": "[[Coffee helps]]"},
                    "Claims/T.md",
                )
            ],
        },
        {"name": "critic plain idea", "role": "critic", "files": [_change(None, _idea())]},
        {
            "name": "critic append",
            "role": "critic",
            "op": "append",
            "files": [_change(_idea(), _idea())],
        },
        {"name": "guardian create", "role": "guardian", "files": [_change(None, _idea())]},
        {"name": "unknown role", "role": "wizard", "files": [_change(None, _idea())]},
        {
            "name": "role in details only",
            "details": {"role": "guardian"},
            "files": [_change(None, _idea())],
        },
        {"name": "custom role cap", "role": "scribe", "files": [_change(None, _idea())]},
        {
            "name": "custom role area cap",
            "role": "scribe",
            "op": "append",
            "files": [_change(_idea(area="[[Health]]"), _idea(area="[[Health]]"))],
        },
        {
            "name": "custom role refuses link",
            "role": "scribe",
            "op": "link",
            "files": [_change(_idea(), _idea())],
        },
        {
            "name": "configuration op",
            "op": "configuration",
            "typedef": None,
            "files": [("_brain/dial.yaml", "mode: focus\n", "mode: explore\n")],
            "raw_texts": True,
        },
        {"name": "undo op", "op": "undo", "files": [_change(_idea(tags=["y"]), _idea())]},
    ]
    for n in range(1, 7):
        for op in ("*", "update_field"):
            cases.append(
                {
                    "name": f"delegation {n} {op}",
                    "op": "update_field",
                    "settings": _levels(n, op),
                    "files": [_change(in_health, in_health | {"tags": ["y"]})],
                }
            )
        cases.append(
            {
                "name": f"delegation star {n}",
                "op": "update_field",
                "settings": {"delegation": {"areas": {"*": {"update_field": n}}}},
                "files": [_change(_idea(), _idea(tags=["y"]))],
            }
        )
        cases.append(
            {
                "name": f"delegation {n} with scribe",
                "op": "update_field",
                "role": "scribe",
                "settings": _levels(n),
                "files": [_change(in_health, in_health | {"tags": ["y"]})],
            }
        )
    for role, op in itertools.product(
        ("archivist", "researcher", "planner", "coach", "critic", "guardian", "gardener"),
        ("create", "update_field", "update_section", "append", "link", "transition", "delete"),
    ):
        cases.append(
            {
                "name": f"role {role} {op}",
                "role": role,
                "op": op,
                "files": [_change(_idea(), _idea(tags=["y"]))],
            }
        )
    return cases


def _files(case: dict[str, Any]) -> list[Any]:
    from brain.history.changelog import FileChange

    if case.get("raw_texts"):
        return [FileChange(*item) for item in case["files"]]
    if "raw" in case:
        return [FileChange(case["files"][0][0], None, case["raw"])]
    return [
        FileChange(path, _text(b, "Body\n"), _text(a, "Body\n")) for path, b, a in case["files"]
    ]


def _run(root: Path, case: dict[str, Any], registry: Any) -> dict[str, Any]:
    from brain.kernel.context import RequestContext
    from brain.write import gateway

    _settings(root, case.get("settings", {}))
    by = case.get("by", AI)
    op = case.get("op", "create")
    kind = case.get("typedef", "idea")
    typedef = registry.types[kind] if kind else None
    files = _files(case)
    result: dict[str, Any] = {"name": case["name"], "by": by, "op": op}
    details = copy.deepcopy(case.get("details", {}))
    runtime = {"session_id": "s1", "task_id": None, "draft": False, "paused": False}
    context = RequestContext(by, role=case.get("role"), **(runtime | case.get("runtime", {})))
    assess_details = {**details, **({"role": case["role"]} if "role" in case else {})}
    try:
        review, level, areas = gateway.assess(
            Index(root), op=op, by=by, files=files, details=assess_details, typedef=typedef
        )
        result["assess"] = {"review": review, "level": level, "areas": sorted(areas)}
    except Exception as exc:
        result["assess"] = {"refused": type(exc).__name__, "message": str(exc)}
    result["assess_details"] = assess_details
    if case.get("submit", True) and typedef is not None:
        result["submit"] = _submit(root, typedef, files, details, case, context)
    return result


def _submit(
    root: Path,
    typedef: Any,
    files: list[Any],
    details: dict[str, Any],
    case: dict[str, Any],
    context: Any,
) -> dict[str, Any]:
    from brain.write.unit import DryRunUnitOfWork

    op, by = case.get("op", "create"), case.get("by", AI)
    captured: list[dict[str, Any]] = []
    try:
        DryRunUnitOfWork(Index(root), context, captured).submit(
            typedef,
            op=op,
            by=by,
            files=files,
            note_id=None,
            details=details,
            summary="s",
            force_review=case.get("force_review", False),
        )
    except Exception as exc:
        return {"refused": type(exc).__name__, "message": str(exc)}
    entry = captured[0]
    return {
        "mode": entry["mode"],
        "force_review": entry["force_review"],
        "details": {k: v for k, v in entry["details"].items() if k != "cv_evidence"},
    }


def _plan_cases(root: Path) -> list[dict[str, Any]]:
    from brain.app.bus import dispatch
    from brain.app.session import Session

    out = []
    for name, settings, flags in (
        ("plan default", {}, {}),
        ("plan review autonomy", {"autonomy": {"level": "review"}}, {}),
        ("plan draft", {}, {"permission_draft": True}),
        ("plan delegation 3", {"delegation": {"areas": {"*": {"*": 3}}}}, {}),
        ("plan guardian", {}, {"role": "guardian"}),
        ("plan value", {}, {"content": {"type": "value", "title": "V", "statement": "s"}}),
    ):
        _settings(root, settings)
        content = flags.pop("content", _idea(title="Planned"))
        session = Session(root, AI, **flags)
        out.append(
            {"name": name, "result": dispatch(session, "permissions plan", {"content": content})}
        )
    return out


def _explain_cases(root: Path) -> list[dict[str, Any]]:
    """Which rules fired for a rule-driven proposal and for one its command always queues."""
    from brain.app.bus import dispatch
    from brain.app.session import Session

    _settings(root, {})
    session = Session(root, AI)
    value = {"type": "value", "title": "Explained", "statement": "s"}
    written = dispatch(session, "write", {"content": value})
    configured = dispatch(
        session,
        "configuration propose",
        {"choices": {"dial": {"mode": "focus"}}, "reason": "Chosen in chat"},
    )
    out = []
    for name, result in (("value write", written), ("configuration", configured)):
        explained = dispatch(
            session, "permissions explain", {"proposal_id": result["data"]["proposal_id"]}
        )
        out.append({"name": name, "rules": explained["data"]["rules"]})
    return out


def capture(vault: Path, shard: tuple[int, int] = (1, 1)) -> dict[str, Any]:
    """All cases, or the K-th of N contiguous slices of them (``shard=(K, N)``). Joining the
    slices' ``cases`` in order gives the full capture; the first slice also holds the rest."""
    from brain.kernel.types.resolve import load_registry

    _seed(vault)
    registry = load_registry(vault)
    every = [*_hand(), *_grid()]
    number, total = shard
    size = -(-len(every) // total)
    cases = [_run(vault, case, registry) for case in every[(number - 1) * size : number * size]]
    if number != 1:
        return {"cases": cases}
    return {
        "cases": cases,
        "permissions_plan": _plan_cases(vault),
        "permissions_explain": _explain_cases(vault),
    }
