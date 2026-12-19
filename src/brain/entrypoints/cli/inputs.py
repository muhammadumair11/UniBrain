"""Argument errors and ``@file`` / ``@-`` input loading shared by every CLI command."""

import json
import sys
from pathlib import Path
from typing import Any

from brain.interfaces.interaction import ArgumentError


def input_records(raw: str) -> list[Any]:
    value = input_record(raw)
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, list):
        raise ArgumentError("Give the records as a JSON array: [{...}, {...}].")
    return value


def input_record(raw: Any) -> Any:
    if not isinstance(raw, str):
        return raw
    if raw == "@-":
        raw = sys.stdin.read()
    elif raw.startswith("@"):
        raw = Path(raw[1:]).read_text(encoding="utf-8-sig")
    return json.loads(raw) if raw.lstrip().startswith(("{", "[")) else raw
