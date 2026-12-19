"""Legacy service marker cleanup; no browser launch or approval authority."""

import json
import time
from pathlib import Path
from typing import Any

from brain.kernel.io import fileio

DISCOVERY = "_brain/runtime/approval-center.json"
REQUEST = "_brain/runtime/approval-request.json"
PROTOCOL = 1


def read(root: Path, path: str = DISCOVERY) -> dict[str, Any]:
    try:
        raw = fileio.read_text(root, path)
        if raw is None or len(raw) > 5000:
            return {}
        result = json.loads(raw)
        return result if isinstance(result, dict) else {}
    except (ValueError, OSError):
        return {}


def write(root: Path, path: str, values: dict[str, Any]) -> None:
    text = json.dumps(values, ensure_ascii=True)
    if fileio.read_text(root, path) is None:
        fileio.write_new(root, path, text)
    else:
        fileio.replace(root, path, text)


def recent(stamp: Any, seconds: int = 10) -> bool:
    return (
        isinstance(stamp, int | float)
        and not isinstance(stamp, bool)
        and 0 <= time.time() - stamp < seconds
    )


def active(root: Path) -> bool:
    state = read(root)
    return (
        state.get("owner_service") is True
        and state.get("stop_requested") is not True
        and state.get("protocol") == PROTOCOL
        and recent(state.get("heartbeat"))
    )
