"""Shared purpose checks for note retrieval."""

import re
from typing import Any


def _label(text: str) -> str:
    return re.sub(r"[^0-9a-z]+", "-", text.casefold()).strip("-")


def denied(use_limits: Any, purpose: str | None) -> bool:
    """Require a stated purpose for scoped records and give exclusions precedence."""
    wanted = _label(purpose or "")
    if isinstance(use_limits, dict):
        allowed = _labels(use_limits.get("only_for", []))
        blocked = _labels(use_limits.get("not_for", []))
    else:
        allowed, blocked = set(), _labels(use_limits)
    if allowed and wanted not in allowed:
        return True
    return bool(blocked) and (not wanted or any(f"-{label}-" in f"-{wanted}-" for label in blocked))


def _labels(labels: Any) -> set[str]:
    if isinstance(labels, str):
        labels = [labels]
    if not isinstance(labels, list):
        return set()
    return {_label(label) for label in labels if isinstance(label, str)} - {""}
