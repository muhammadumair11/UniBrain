"""Bounded resumable batches reuse the ordinary import command and its policy checks."""

from pathlib import Path
from typing import Any

from brain.app.command import command
from brain.app.session import Session
from brain.kernel.assets import ImportSpec, needs_copy_decision
from brain.kernel.envelope import Envelope, response
from brain.read import document_import_plan
from brain.write.documents import prepare


@command(
    "document import-plan",
    "Inventory an explicitly supplied document directory.",
    read_only=True,
    response_limit="fail",
)
def import_plan(session: Session, path: str, defaults: dict[str, Any] | None = None) -> Envelope:
    """Return a source-bound plan, exclusions and byte counts without writing the vault."""
    return response(document_import_plan.inventory(session.root, path, defaults or {}))


@command(
    "document import-run", "Import a bounded batch from an unchanged source plan.", read_only=False
)
def import_run(
    session: Session, plan: dict[str, Any], cursor: int = 0, limit: int = 25
) -> Envelope:
    """Each item passes the common bus; retries reuse exact editions instead of duplicating them."""
    items = document_import_plan.validated(plan)
    if not 0 <= cursor <= len(items) or not 1 <= limit <= 100:
        raise ValueError("Use a valid cursor and a batch limit between 1 and 100.")
    if not session.owner and any(
        needs_copy_decision(Path(item["path"])) for item in items[cursor : cursor + limit]
    ):
        raise ValueError(
            "Migrate facts only. For an explicitly requested original, use document import "
            "on that single file and review its copy decision."
        )
    receipts: list[dict[str, Any]] = []
    for item in items[cursor : cursor + limit]:
        source, asset = prepare(
            session.root, item["path"], ImportSpec.model_validate(item["content"])
        )
        if asset.digest != item["digest"] or asset.size != item["size"]:
            raise ValueError("A planned source changed; inventory again before importing it.")
        result = session.dispatch(
            "document import", {"path": str(source), "content": item["content"]}
        )
        receipts.append({"digest": asset.digest, "result": result})
        if not result["ok"] or result.get("data", {}).get("proposal_id"):
            break
    next_cursor = cursor + sum(
        bool(r["result"]["ok"]) and not r["result"].get("data", {}).get("proposal_id")
        for r in receipts
    )
    return response(
        {
            "receipts": receipts,
            "next_cursor": next_cursor,
            "done": next_cursor == len(items),
            "plan_digest": plan["digest"],
        }
    )
