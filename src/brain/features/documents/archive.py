"""Resumable conversion of recognized in-vault archives, retaining historical sources."""

from __future__ import annotations

import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from brain.app.command import command
from brain.app.session import Session
from brain.kernel.assets import filename, scratch_prefix
from brain.kernel.blocks.digest import sha256_json, sha256_text
from brain.kernel.envelope import Envelope, response
from brain.read import document_archive, document_import_plan
from brain.read.reader import read_note


def _source(session: Session, ref: str) -> str:
    result = read_note(session.index, session.registry, ref, depth="full")
    if not result.ok or result.withheld or result.type != "source" or not result.text:
        raise ValueError("The archive source is unavailable in this session.")
    return result.text


@command(
    "document recover-plan",
    "Inventory selected encoded archive originals without changes.",
    read_only=True,
    response_limit="fail",
)
def recover_plan(session: Session, refs: list[str]) -> Envelope:
    """Bind each parent and ordered chunk to its current readable content."""
    if not refs or len(refs) > 5000 or len(set(refs)) != len(refs):
        raise ValueError("Select between 1 and 5000 distinct archive sources.")
    items = []
    for ref in refs:
        item = document_archive.describe(ref, _source(session, ref))
        item["chunk_digests"] = [sha256_text(_source(session, chunk)) for chunk in item["chunks"]]
        items.append(item)
    plan = {
        "version": 1,
        "expires": int(time.time()) + 86400,
        "items": items,
        "total_bytes": sum(i["size"] for i in items),
        "kind": "archive-recovery",
    }
    return response({**plan, "digest": sha256_json(plan, sort_keys=True)})


def _parts(session: Session, item: dict[str, Any]) -> Iterator[str]:
    text = _source(session, item["ref"])
    if sha256_text(text) != item["source_digest"]:
        raise ValueError("An archive source changed after planning; prepare a new recovery plan.")
    if not item["chunks"]:
        yield document_archive.payload(text)
    for ref, expected in zip(item["chunks"], item["chunk_digests"], strict=True):
        chunk = _source(session, ref)
        if sha256_text(chunk) != expected:
            raise ValueError(
                "An archive chunk changed after planning; prepare a new recovery plan."
            )
        yield document_archive.payload(chunk)


@command(
    "document recover-run",
    "Recover a bounded batch of verified archive originals.",
    read_only=False,
)
def recover_run(
    session: Session, plan: dict[str, Any], cursor: int = 0, limit: int = 10
) -> Envelope:
    """Convert originals through document import; retain every encoded archive and provenance."""
    items = document_import_plan.validated(plan)
    if (
        plan.get("kind") != "archive-recovery"
        or not 0 <= cursor <= len(items)
        or not 1 <= limit <= 50
    ):
        raise ValueError("Use an archive recovery plan, valid cursor and batch limit 1 to 50.")
    receipts = []
    for item in items[cursor : cursor + limit]:
        with tempfile.TemporaryDirectory(prefix=scratch_prefix(session.root, "archive")) as folder:
            path = Path(folder) / filename(item["filename"], note_safe=False)
            with path.open("w+b") as output:
                document_archive.decode(_parts(session, item), output, item)
            result = session.dispatch(
                "document import",
                {
                    "path": str(path),
                    "content": {
                        "title": (
                            f"Archived {Path(item['filename']).stem[:105]} {item['digest'][:10]}"
                        ),
                        "edition": "historical-archive",
                        "previous": f"[[{item['ref']}]]",
                        "summary": "Verified historical original from the linked archive. "
                        "No current status or preferred version is inferred.",
                    },
                },
            )
        receipts.append({"source": item["ref"], "digest": item["digest"], "result": result})
        if not result["ok"] or result.get("data", {}).get("proposal_id"):
            break
        cursor += 1
    return response(
        {
            "receipts": receipts,
            "next_cursor": cursor,
            "done": cursor == len(items),
            "plan_digest": plan["digest"],
        }
    )
