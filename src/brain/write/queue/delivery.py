"""Track consecutive review pages in the durable proposal across CLI invocations."""

from pathlib import Path
from typing import Any

from brain.kernel.context import RequestContext
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.write.queue.models import ReviewError
from brain.write.queue.store import RECORDS


def _advance(data: dict[str, Any], details: dict[str, Any]) -> bool:
    expected = details.get("review_cursor")
    start = [data.get("offset", 0), data.get("fragment", 0)]
    if start != [0, 0] and start != expected:
        raise ReviewError("Review pages out of sequence. Restart review show at offset 0.")
    if "next_offset" not in data:
        return details.pop("review_cursor", None) is not None
    details["review_cursor"] = [data["next_offset"], data.get("next_fragment", 0)]
    return True


def delivered(root: Path, context: RequestContext, data: dict[str, Any]) -> None:
    """Only the proposing client in the original role and session can advance a review."""
    review = data["review"]
    identifier = review.get("proposal_id") or data.get("proposal_id")
    if (
        not identifier
        or identifier == "preview"
        or not context.ai
        or review.get("status", data.get("status")) != "pending"
    ):
        return
    if "rows" not in review:
        return
    with vault_lock(root, by=context.actor):
        record = RECORDS.read(root, identifier)
        if not record or record["by"] != context.actor or record["status"] != "pending":
            return
        details = record["details"]
        route = details.get("approval_route", {})
        if (
            route.get("session_id") not in (None, context.session_id)
            or details.get("role") != context.role
            or route.get("digest") != review.get("approval", {}).get("digest")
        ):
            return
        if _advance(data, details):
            fileio.replace(root, RECORDS.path(identifier), RECORDS.dumps(record))
