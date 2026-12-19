"""Turn previews, proposals and progress into text for people, from one source.

Pure functions over plain data. Markdown tables escape every cell; a plan preview is described
as a heading, one section per consequence (remove, replace, keep) and a notice, so the terminal
prompt and the owner's terminal fallback show the same thing.
"""

from __future__ import annotations

import html
import json
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

PLAN_SECTIONS = (("remove", "Will remove"), ("replace", "Will replace"), ("keep", "Will keep"))


def display(value: Any) -> str:
    """Text as given; anything else as compact JSON."""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)


def cell(value: Any) -> str:
    """One Markdown table cell: HTML-escaped, with pipes and line breaks made safe."""
    return (
        html.escape(display(value)).replace("|", "&#124;").replace("\r", "").replace("\n", "<br>")
    )


def table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines.extend("| " + " | ".join(cell(value) for value in row) + " |" for row in rows)
    return "\n".join(lines)


def plan_heading(preview: Mapping[str, Any], *, label: str = "Operation") -> str:
    return f"{label}: {preview['operation']}\nVault: {preview.get('vault') or 'None configured'}"


def plan_counts(preview: Mapping[str, Any]) -> str:
    return "  /  ".join(f"{len(preview.get(key, []))} {key}" for key, _ in PLAN_SECTIONS)


def plan_lines(preview: Mapping[str, Any]) -> list[str]:
    """The preview as separate messages for a terminal, in reading order."""
    lines = [plan_heading(preview)]
    for key, _ in PLAN_SECTIONS:
        lines.append(f"\n{key.capitalize()}:")
        lines.extend(f"  {item}" for item in preview.get(key, []))
    lines.append(preview.get("notice", ""))
    return lines


def proposal_text(data: Mapping[str, Any]) -> str | None:
    """A proposal's review table and how to decide it, or None when ``data`` holds no table."""
    review = data.get("review")
    table_text = review.get("table_markdown") if isinstance(review, Mapping) else None
    if isinstance(review, Mapping) and "total_rows" in data:
        # Fragments and the digest must survive the human-readable CLI too.
        return json.dumps(data, ensure_ascii=False, indent=2)
    if not table_text:
        return None
    if isinstance(review, Mapping) and review.get("groups"):
        groups = [f"- {group['id']}  {', '.join(group['paths'])}" for group in review["groups"]]
        table_text += "\n\nIndependent approval groups\n" + "\n".join(groups)
    return (
        f"Proposal: {data.get('proposal_id', '')}\n{table_text}\n"
        "Review and decide this proposal in chat with your AI client "
        "(`review show`, then `review decide`)."
    )


def progress_lines(data: Mapping[str, Any]) -> str:
    """Onboarding progress per section, one line each, when the status carries it."""
    lines = []
    for section in data.get("sections") or []:
        parts = [f"{section['answered']} of {section['total']} answered"]
        parts += [f"{section[key]} {key}" for key in ("declined", "later") if section.get(key)]
        if section["required_open"]:
            parts.append(f"{section['required_open']} required left")
        lines.append(f"{section['name']}: " + ", ".join(parts))
    track = f"Track: {data['track']}\n" if data.get("track") else ""
    return ("\n\n" + track + "\n".join(lines)) if lines else ""
