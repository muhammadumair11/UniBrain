"""Shared health signals for AI review and confidential defaults."""

import re
from collections.abc import Mapping
from typing import Any

_TAGS = {"health", "health-log", "mental-health", "sleep", "medical", "symptoms", "medication"}
_SIGNALS = re.compile(
    r"\b(?:health[- ]?log|mental health|headaches?|symptoms?|medications?|blood pressure|"
    r"sleep log|workout log|migraines?|fever|insomnia|panic attacks?|anxiety|depression|"
    r"chest pain|nausea|dizziness|blood sugar|heart rate|prescriptions?|"
    r"(?:slept|sleeping) (?:badly|poorly|well|only|for|\d+)|(?:poor|bad|broken) sleep|"
    r"(?:can['\u2019]t|couldn['\u2019]t|cannot|unable to|trouble) (?:fall asleep|sleep)|"
    r"(?:feel(?:ing)?|felt|i am|i['\u2019]m) (?:very |really |a bit )?"
    r"(?:low|down|depressed|anxious|dizzy|sick|unwell|nauseous|exhausted)|"
    r"(?:low|depressed) mood)\b",
    re.I,
)


def health_entry(fields: Mapping[str, Any], text: str) -> bool:
    tags = fields.get("tags") or []
    if isinstance(tags, str):
        tags = [tags]
    if isinstance(tags, (list, tuple)) and any(
        str(tag).strip().casefold().lstrip("#").split("/")[0] in _TAGS for tag in tags
    ):
        return True
    kind = fields.get("type")
    if kind == "journal":
        mood = str(fields.get("mood") or "").strip().casefold()
        if fields.get("energy") is not None or mood in {
            "low",
            "down",
            "anxious",
            "depressed",
            "distressed",
            "hopeless",
            "panicked",
            "exhausted",
        }:
            return True
        text = f"{text}\nFeeling {mood}"
    if kind not in ("journal", "capture", "note"):
        return False
    title = str(fields.get("title", ""))
    return title.casefold().startswith("health ") or bool(
        _SIGNALS.search(f"{title}\n{fields.get('statement', '')}\n{text}")
    )
