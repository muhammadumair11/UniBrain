"""Machine-checkable onboarding recipe."""

from pathlib import Path
from typing import Any

from brain.agency.policy import settings
from brain.attention.alignment import Hierarchy
from brain.core.catalog import Catalog
from brain.core.types import Registry
from brain.secrets.store import SecretStoreError, encrypted_value
from brain.self.safeguards import FEATURES

# Each item is (what, why, template type, field or section, expected value).
PARTS = (
    (
        "Start with your CV",
        (
            (
                "Please attach your CV or paste its text (or say skip)",
                "Prefill supported facts, then ask only for missing answers and personal choices.",
                "cv",
                "intake",
                None,
            ),
        ),
    ),
    (
        "Identity",
        (
            (
                "Record your name",
                "Identify the person this vault describes.",
                "profile",
                "name",
                None,
            ),
            (
                "Record how to address you",
                "Use your preferred name.",
                "profile",
                "preferred_name",
                None,
            ),
            ("Record your pronouns", "Use language you choose.", "profile", "pronouns", None),
            (
                "Record your location and timezone",
                "Give local plans the right context.",
                "profile",
                "location",
                None,
            ),
            (
                "Record your timezone",
                "Interpret dates and reminders on your schedule.",
                "profile",
                "timezone",
                None,
            ),
            (
                "Record your languages",
                "Choose the language that works for each task.",
                "profile",
                "languages",
                None,
            ),
        ),
    ),
    (
        "Who you are and want to be",
        (
            ("Write one value", "Give every skill your compass.", "value", "statement", None),
            (
                "Write who you want to become",
                "Let the weekly review measure the gap.",
                "aspiration",
                "statement",
                None,
            ),
            (
                "Choose the dial",
                "Decide how creative and how blunt the AI should be.",
                "file",
                "_brain/dial.yaml",
                None,
            ),
            (
                "Choose a privacy profile",
                "Decide what the AI may read and keep.",
                "file",
                "_brain/privacy.yaml",
                None,
            ),
        ),
    ),
    (
        "Life context",
        (
            (
                "Describe your current life stage and household if useful",
                "Give plans the context you choose.",
                "note",
                "tags",
                "life-context",
            ),
            (
                "Record constraints on time, travel, or resources",
                "Make plans you can follow.",
                "note",
                "tags",
                "constraints",
            ),
        ),
    ),
    (
        "Work and roles",
        (
            (
                "Describe a role, responsibilities, and how you measure success",
                "Clarify what your work requires.",
                "note",
                "tags",
                "work-role",
            ),
            (
                "Record a relevant organisation",
                "Link work and people to their context.",
                "organization",
                "title",
                None,
            ),
        ),
    ),
    (
        "Background",
        (
            (
                "Summarise education and previous work",
                "Help new plans build on your experience.",
                "note",
                "tags",
                "background",
            ),
            (
                "Record a key achievement with a supporting source",
                "Keep evidence you can return to.",
                "claim",
                "basis",
                None,
            ),
        ),
    ),
    (
        "Skills",
        (
            (
                "Record a skill and its current level",
                "Choose what to practise next.",
                "skill",
                "level",
                None,
            ),
        ),
    ),
    (
        "Goals",
        tuple(
            (
                f"Write a {label} goal with a way to measure it",
                "Make progress observable.",
                "goal",
                "horizon+measure",
                code,
            )
            for label, code in (("three-month", "3m"), ("one-year", "1y"), ("five-year", "5y"))
        ),
    ),
    (
        "Areas",
        tuple(
            (
                f"Describe what good looks like in {area}",
                "Give ongoing responsibilities a review point.",
                "area",
                "tags+standard",
                area,
            )
            for area in ("health", "finances", "career", "home", "relationships", "learning")
        ),
    ),
    (
        "Projects",
        (
            (
                "Record an active project, its outcome, and its next action",
                "Make the next step easy to find.",
                "project",
                "status+outcome+next_actions",
                "active",
            ),
        ),
    ),
    (
        "People",
        (
            (
                "Record a key relationship and its context",
                "Keep track of what you choose to remember.",
                "person",
                "relationship",
                None,
            ),
        ),
    ),
    (
        "Preferences",
        tuple(
            (
                f"Record a preference for {domain}",
                "Help the vault adapt to your choices.",
                "preference",
                "domain",
                domain,
            )
            for domain in ("communication", "learning", "work", "decisions", "ai")
        ),
    ),
    (
        "Routines",
        (
            (
                "Record a daily routine",
                "Make recurring steps easy to repeat.",
                "playbook",
                "tags",
                "daily-routine",
            ),
            (
                "Record a weekly review routine",
                "Set aside time to update goals.",
                "playbook",
                "tags",
                "weekly-review",
            ),
        ),
    ),
    (
        "Boundaries for AI",
        (
            (
                "Set the constitution's red lines",
                "Make your limits clear.",
                "constitution",
                "red_lines",
                None,
            ),
            (
                "Record which routine actions may be delegated",
                "Decide which changes need approval.",
                "note",
                "tags",
                "ai-boundaries",
            ),
            (
                "Choose which reflection features to enable",
                "Decide how much self-reflection support you want.",
                "self setup",
                "choices",
                None,
            ),
        ),
    ),
    (
        "Accounts and secrets",
        (
            (
                "List important accounts without credentials",
                "Know which accounts need protection.",
                "note",
                "tags",
                "account-inventory",
            ),
            (
                "Store a credential through secret add",
                "Protect sensitive values with the master password.",
                "secret",
                "stored",
                None,
            ),
        ),
    ),
    (
        "Documents",
        (
            (
                "Record an important document and where you keep it",
                "Find it again without storing more than you need.",
                "note",
                "tags",
                "document",
            ),
        ),
    ),
    (
        "Sources and imports",
        (
            (
                "Record a useful source",
                "Keep the origin of information you reuse.",
                "source",
                "title",
                None,
            ),
            (
                "List existing notes or files worth bringing over",
                "Choose what belongs in this vault.",
                "note",
                "tags",
                "import-plan",
            ),
        ),
    ),
    (
        "First review",
        (
            (
                "Write your first weekly review and one next step",
                "Try the review process once.",
                "journal",
                "tags",
                "first-review",
            ),
        ),
    ),
)

FEATURE_HELP = dict(
    zip(
        FEATURES,
        (
            "Summarise recorded context around notes and decisions.",
            "Use a template to observe a thought or feeling in your own words.",
            "Review proposed patterns backed by your own notes.",
            "Compare recorded activity with stated priorities.",
            "Summarise links and activity over a period.",
            "Track how your leaning between two priorities changes.",
            "Group observations by optional body, energy, or mind tags.",
            "Read reflections grounded in your recorded words.",
            "Offer a pause or occasional review prompt.",
        ),
        strict=True,
    )
)


def _matches(fields: dict[str, Any], rule: str, expected: str | None) -> bool:
    name, *required = rule.split("+")
    value = fields.get(name)
    if not value or not all(fields.get(key) for key in required):
        return False
    if isinstance(value, list):
        return expected is None or expected in value
    return expected is None or value == expected


def progress(root: Path, registry: Registry, *, configured: bool = True) -> dict[str, Any]:
    from brain.onboarding.gate import REQUIRED, decisions, item_id

    selected = decisions(root)
    graph = Hierarchy(root, registry, "onboarding")
    rows = list(graph.records.values())
    pending = []
    total = 0
    complete = 0
    from brain.onboarding import cv

    cv_state = cv.status(root)
    optional = settings(root, "self")
    for number, (part, items) in enumerate(PARTS, 1):
        for what, why, template, rule, expected in items:
            key = item_id(template, rule, expected)
            total += 1
            if template == "cv":
                done = cv_state["resolved"]
            elif template == "file":
                done = (root / rule).is_file()
            elif template == "self setup":
                done = all(type(optional.get(feature)) is bool for feature in FEATURES)
            elif template == "secret":
                done = False
                for entry in Catalog.scan(root).notes():
                    if entry.type != "secret" or entry.id is None:
                        continue
                    try:
                        encrypted_value(root, entry.id)
                    except SecretStoreError:
                        continue
                    done = True
                    break
            else:
                done = any(
                    row["type"] == template and _matches(row, rule, expected) for row in rows
                )
            if template in {"file", "self setup"}:
                done = done and selected.get(key) == "confirmed"
            if key not in REQUIRED and selected.get(key) in {"declined", "not-applicable"}:
                done = True
            if done:
                complete += 1
            else:
                if template == "cv" and cv_state.get("decision") == "awaiting-review":
                    what = "Review the pending CV extraction before continuing"
                pending.append(
                    {
                        "id": key,
                        "required": key in REQUIRED,
                        "part": number,
                        "name": part,
                        "what": what,
                        "why": why,
                        "template": template,
                        "rule": rule,
                        "expected": expected,
                        "existing_records": [
                            {"path": path, "title": row["title"]}
                            for path, row in graph.records.items()
                            if row["type"] == template
                        ][:5],
                    }
                )
    return {
        "status": "complete" if not pending else "in-progress",
        "complete": complete,
        "total": total,
        "percent": round(100 * complete / total),
        "next": pending[:3] if cv_state["resolved"] else pending[:1],
        "pending": pending,
        "features": FEATURE_HELP if configured else {},
        "cv": cv.guidance(root),
    }


def guide() -> str:
    lines = [
        "# Getting started",
        "",
        "Normal UniBrain operations stay locked until onboarding is complete.",
        "Resolve every item with a record or an explicit owner decision where permitted.",
        "Never put passwords in chat; credential storage is optional and can be declined.",
        "Use `unibrain onboarding` to check progress.",
        "First share a CV (or explicitly skip). Supported facts follow the shared autonomy policy.",
        "Then answer only missing items and personal choices, one question at a time.",
        "",
    ]
    for number, (part, items) in enumerate(PARTS, 1):
        lines.extend((f"## {number}. {part}", ""))
        for what, why, template, rule, expected in items:
            check = f"`{rule}`" + (
                f" equals or includes `{expected}`" if expected else " is recorded"
            )
            lines.append(f"- **{what}**. {why} Use `{template}`. Complete when {check}.")
        lines.append("")
    lines.extend(
        (
            "## Optional self-understanding features",
            "",
            "Use `unibrain self setup FEATURE --enable` or `--disable` for each choice.",
            "",
        )
    )
    lines.extend(f"- `{feature}`. {text}" for feature, text in FEATURE_HELP.items())
    return "\n".join(lines) + "\n"
