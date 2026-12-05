"""Versioned, deterministic proposal presentation shared by every transport."""

import html
import json
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from brain.agency.configuration import PATHS, SPECS
from brain.core.note import Note
from brain.history.changelog import FileChange
from brain.interfaces.registry import load_registry

HEADERS = ("Setting", "Current", "Available options", "Proposed selection", "Effect")
KEYS = ("setting", "current", "options", "selected", "effect")


def display(value: Any) -> str:
    return (
        json.dumps(value, ensure_ascii=False, default=str) if not isinstance(value, str) else value
    )


def markdown(rows: list[dict[str, Any]]) -> str:
    def cell(value: Any) -> str:
        return (
            html.escape(display(value))
            .replace("|", "&#124;")
            .replace("\r", "")
            .replace("\n", "<br>")
        )

    lines = ["| " + " | ".join(HEADERS) + " |", "| " + " | ".join("---" for _ in HEADERS) + " |"]
    lines.extend("| " + " | ".join(cell(row[key]) for key in KEYS) + " |" for row in rows)
    return "\n".join(lines)


def html_table(rows: list[dict[str, Any]]) -> str:
    headers = "".join(f"<th>{name}</th>" for name in HEADERS)
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape(display(row[key]))}</td>" for key in KEYS) + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{headers}</tr></thead><tbody>{body}</tbody></table>"


def rows(root: Path, files: list[FileChange]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in files:
        name = next((name for name, path in PATHS.items() if path == item.path), None)
        if name:
            before = YAML(typ="safe").load(item.before or "{}") or {}
            after = YAML(typ="safe").load(item.after or "{}") or {}
            specs = SPECS.get(name, {})
        elif item.path.startswith("_brain/client-plans/"):
            new_plan = json.loads(item.after or "{}")
            before = {"connection": "Not configured", "MCP addition": None}
            after = {"connection": "Connect", "MCP addition": new_plan.get("patch")}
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
        elif item.path.endswith(".md"):
            old, new = Note.parse(item.before or ""), Note.parse(item.after or "")
            before, after = old.fields(), new.fields()
            before["body"], after["body"] = old.body, new.body
            definition = load_registry(root).types.get(
                str(after.get("type", before.get("type", "")))
            )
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
        else:
            before, after, specs = {"content": item.before}, {"content": item.after}, {}
        if name == "delegation":

            def flattened(values: dict[str, Any]) -> dict[str, Any]:
                return {
                    "promotion_after": values.get("promotion_after", 5),
                    **{
                        f"areas.{area}.{op}": level
                        for area, operations in values.get("areas", {}).items()
                        for op, level in operations.items()
                    },
                }

            before, after = flattened(before), flattened(after)
        if name == "permissions":
            specs = {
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
        for key in sorted(before.keys() | after.keys()):
            if key in {"updated", "created", "id", "source", "capture_excerpt"}:
                continue
            if before.get(key) == after.get(key) and item.before is not None:
                continue
            options, effect = specs.get(
                key, (["Schema-valid content"], "Changes the displayed content.")
            )
            if name == "delegation":
                options, effect = (
                    [1, 2, 3, 4, 5, 6] if key.startswith("areas.") else ["Positive integer"],
                    "Changes per-area AI authority; other safeguards still apply.",
                )
            result.append(
                {
                    "setting": f"{item.path}: {key}",
                    "current": before.get(key),
                    "options": options,
                    "selected": after.get(key),
                    "effect": effect or "Changes this record field.",
                }
            )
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
    items = rows(root, proposal.files)
    for row in items:
        for path, excerpt in proposal.details.get("cv_evidence", {}).items():
            if row["setting"].startswith(path + ":"):
                row["effect"] += " CV evidence: " + excerpt
    return {
        "version": 1,
        "proposal_id": proposal.id,
        "status": proposal.status.value,
        "reason": proposal.summary,
        "rows": items,
        "table_markdown": markdown(items),
        "approval": proposal.details.get("approval_route", {"mode": "local"}),
    }
