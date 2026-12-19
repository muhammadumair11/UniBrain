"""A folder of JSON records named by identifier: proposals, tasks and later other engine state.

Records are written with sorted keys and a trailing newline, so the same value always gives the
same bytes and digests stay stable. Callers keep their own identifier rules and write path
(plain replace, or through the change log).
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from brain.kernel.io import fileio


def _iso_date(value: Any) -> str:
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    raise TypeError(f"Unsupported JSON value: {type(value).__name__}")


def dumps(value: Any, *, indent: int = 2) -> str:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=indent, default=_iso_date)
        + "\n"
    )


@dataclass(frozen=True)
class JsonFolder:
    """Vault-relative JSON records ``<folder>/<prefix><id>.json``."""

    folder: str
    prefix: str
    check: Callable[[str], None]
    indent: int = 2

    def path(self, identifier: str) -> str:
        self.check(identifier)
        return f"{self.folder}/{identifier}.json"

    def dumps(self, value: Any) -> str:
        return dumps(value, indent=self.indent)

    def read(self, root: Path, identifier: str) -> Any | None:
        raw = fileio.read_text(root, self.path(identifier))
        return None if raw is None else json.loads(raw)

    def identifiers(self, root: Path) -> list[str]:
        folder = fileio.vault_path(root, self.folder)
        if not folder.is_dir():
            return []
        return [path.stem for path in sorted(folder.glob(f"{self.prefix}*.json"))]
