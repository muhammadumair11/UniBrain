"""Read-only, source-bound batch inventories with explicit size and expiry checks."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from brain.kernel.assets import ImportSpec, detect, source_file
from brain.kernel.blocks.digest import sha256_json, sha256_stream

MAX_FILES = 5000


def inventory(root: Path, folder: str, defaults: dict[str, Any]) -> dict[str, Any]:
    """Inventory only an explicitly supplied directory; do not follow linked or hidden trees."""
    directory = Path(folder).absolute()
    if not directory.is_dir() or directory.is_symlink() or directory.is_junction():
        raise ValueError("Supply an ordinary source directory.")
    items: list[dict[str, Any]] = []
    rejected: list[dict[str, str]] = []
    for parent, directories, names in os.walk(directory, followlinks=False):
        directories[:] = sorted(
            d
            for d in directories
            if not d.startswith(".")
            and d not in {"_brain", "node_modules", "__pycache__"}
            and not (Path(parent) / d).is_junction()
        )
        for name in sorted(names):
            path = Path(parent) / name
            if len(items) + len(rejected) >= MAX_FILES:
                raise ValueError(
                    "Import plans support at most 5000 files; select a smaller folder."
                )
            try:
                source = source_file(str(path), root)
                spec = ImportSpec.model_validate({"title": source.stem[:140], **defaults})
                media = detect(source)
                with source.open("rb") as stream:
                    digest, size = sha256_stream(stream, limit=spec.max_bytes)
                if "title" not in defaults:
                    spec.title = f"{source.stem[:128]} {digest[:8]}"
                items.append(
                    {
                        "path": str(source),
                        "digest": digest,
                        "size": size,
                        "media_type": media,
                        "content": spec.model_dump(),
                    }
                )
            except (OSError, ValueError):
                rejected.append({"path": str(path), "reason": "unsupported, unsafe or over-limit"})
    plan = {
        "version": 1,
        "expires": int(time.time()) + 86400,
        "items": items,
        "rejected": rejected,
        "total_bytes": sum(i["size"] for i in items),
    }
    return {**plan, "digest": sha256_json(plan, sort_keys=True)}


def validated(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """A digest binds source bytes and registration choices; it never grants permission."""
    body = {k: v for k, v in plan.items() if k != "digest"}
    if (
        plan.get("version") != 1
        or int(plan.get("expires", 0)) < time.time()
        or sha256_json(body, sort_keys=True) != plan.get("digest")
    ):
        raise ValueError("The import plan changed or expired; inventory the sources again.")
    items = plan.get("items")
    if not isinstance(items, list) or len(items) > MAX_FILES:
        raise ValueError("The import plan has an invalid item list.")
    return items
