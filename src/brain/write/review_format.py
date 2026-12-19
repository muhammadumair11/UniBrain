"""Versioned, deterministic proposal presentation shared by every transport."""

import html
import json
from pathlib import Path
from typing import Any

from brain.agency.configuration import PATHS, SPECS
from brain.history.changelog import FileChange
from brain.kernel.blocks import render
from brain.kernel.blocks.render import display as display
from brain.kernel.blocks.yaml_text import load_yaml
from brain.kernel.envelope import json_value
from brain.kernel.notes.note import Note
from brain.kernel.types.resolve import load_registry

HEADERS = ("Setting", "Current", "Available options", "Proposed selection", "Effect")
KEYS = ("setting", "current", "options", "selected", "effect")


def markdown(rows: list[dict[str, Any]]) -> str:
    return render.table(HEADERS, ([row[key] for key in KEYS] for row in rows))


def html_table(rows: list[dict[str, Any]]) -> str:
    headers = "".join(f"<th>{name}</th>" for name in HEADERS)
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape(display(row[key]))}</td>" for key in KEYS) + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{headers}</tr></thead><tbody>{body}</tbody></table>"


_PERMISSION_SPECS: dict[str, Any] = {
    "version": ([1], "Version of the permission contract."),
    "chat_types": (
        ["Explicit ordinary record types"],
        "Legacy field retained for compatibility; all approval decisions use chat.",
    ),
    "expires_minutes": (["1 to 1440 minutes"], "Limits chat proposal lifetime."),
    "grants": (
        ["Explicit scoped grants"],
        "Changes future AI authority within the displayed scope and limits.",
    ),
}


def _flattened(values: dict[str, Any]) -> dict[str, Any]:
    return {
        "promotion_after": values.get("promotion_after", 5),
        **{
            f"areas.{area}.{op}": level
            for area, operations in values.get("areas", {}).items()
            for op, level in operations.items()
        },
    }


def _values(
    root: Path, item: FileChange, name: str | None
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The values before and after a file change, and the specs that describe them."""
    if name:
        before = load_yaml(item.before or "{}") or {}
        after = load_yaml(item.after or "{}") or {}
        return before, after, SPECS.get(name, {})
    if item.path.startswith("_brain/client-plans/"):
        new_plan = json.loads(item.after or "{}")
        specs = {
            "connection": (
                ["Connect", "Keep current configuration"],
                "Connects this detected client to UniBrain.",
            ),
            "MCP addition": (
                ["Engine-generated connection entry"],
                "Adds only this entry to " + new_plan.get("target", ""),
            ),
        }
        return (
            {"connection": "Not configured", "MCP addition": None},
            {"connection": "Connect", "MCP addition": new_plan.get("patch")},
            specs,
        )
    if item.path.endswith(".md"):
        old, new = Note.parse(item.before or ""), Note.parse(item.after or "")
        before, after = old.fields(), new.fields()
        before["body"], after["body"] = old.body, new.body
        definition = load_registry(root).types.get(str(after.get("type", before.get("type", ""))))
        specs = (
            {
                key: (
                    list(spec.values) or ["Free-form value matching the record schema"],
                    spec.description,
                )
                for key, spec in definition.all_fields().items()
            }
            if definition
            else {}
        )
        return before, after, specs
    return {"content": item.before}, {"content": item.after}, {}


def _file_rows(root: Path, item: FileChange) -> list[dict[str, Any]]:
    name = next((name for name, path in PATHS.items() if path == item.path), None)
    before, after, specs = _values(root, item, name)
    if name == "delegation":
        before, after = _flattened(before), _flattened(after)
    if name == "permissions":
        specs = _PERMISSION_SPECS
    result: list[dict[str, Any]] = []
    for key in sorted(before.keys() | after.keys()):
        if key in {"updated", "created", "id", "source", "capture_excerpt"}:
            continue
        if before.get(key) == after.get(key) and item.before is not None:
            continue
        options, effect = specs.get(
            key, (["Schema-valid content"], "Changes the displayed content.")
        )
        selected = after.get(key)
        if name == "delegation":
            options, effect = (
                [1, 2, 3, 4, 5, 6] if key.startswith("areas.") else ["Positive integer"],
                "Changes per-area AI authority; other safeguards still apply.",
            )
            if key not in after:
                selected = "removed"
        result.append(
            {
                "setting": f"{item.path}: {key}",
                "current": before.get(key),
                "options": options,
                "selected": selected,
                "effect": effect or "Changes this record field.",
            }
        )
    return result


def rows(root: Path, files: list[FileChange]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in files:
        result += _file_rows(root, item)
    if not result:
        result.append(
            {
                "setting": "No content change",
                "current": None,
                "options": ["Keep current state"],
                "selected": None,
                "effect": "No content change.",
            }
        )
    return result


def presentation(root: Path, proposal: Any) -> dict[str, Any]:
    from brain.write.queue.partial import groups

    items = json_value(rows(root, proposal.files))
    components: list[dict[str, Any]] = []
    migration = proposal.details.get("migration")
    if (isinstance(migration, dict) or migration == "information-only") and len(proposal.files) > 1:
        components = groups(root, proposal)
        membership = {path: group["id"] for group in components for path in group["paths"]}
        for row in items:
            path = row["setting"].rsplit(": ", 1)[0]
            if path in membership:
                row["group_id"] = membership[path]
    for row in items:
        for path, excerpt in proposal.details.get("cv_evidence", {}).items():
            if row["setting"].startswith(path + ":"):
                row["effect"] += " CV evidence: " + excerpt
        for path, excerpt in proposal.details.get("import_evidence", {}).items():
            if row["setting"].startswith(path + ":"):
                row["effect"] += " Evidence: " + excerpt
    return {
        "version": 1,
        "proposal_id": proposal.id,
        "status": proposal.status.value,
        "reason": proposal.summary,
        "rows": items,
        **({"groups": components} if components else {}),
        "table_markdown": markdown(items),
        "approval": proposal.details.get("approval_route", {"mode": "local"}),
    }
