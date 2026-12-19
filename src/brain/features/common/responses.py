"""Envelope helpers for read, write, commit and proposal results."""

from typing import Any

from brain.app.session import Session
from brain.history import gitbatch
from brain.kernel.envelope import Envelope, failure, json_value, message, response
from brain.read import context, find, reader
from brain.write import create, edit, queue


def read_response(result: Any) -> Envelope:
    data = json_value(result)
    del data["issues"], data["ok"]
    if isinstance(result, context.ContextBundle) and result.goal_context is None:
        del data["goal_context"]
        for item in data["items"]:
            del item["goal_evidence"]
    return response(data, issues=result.issues)


def write_response(result: edit.EditResult | create.CreateResult) -> Envelope:
    data: dict[str, Any] = {
        "path": result.path,
        "changed": result.change is not None,
        "proposal_id": result.proposal.id if result.proposal else None,
        "review": result.proposal.review if result.proposal else None,
    }
    if isinstance(result, create.CreateResult):
        data.update(id=result.id, written=result.written, text=result.text if result.ok else None)
    notices = []
    if result.change and result.change.details.get("delegation_level") == 5:
        notices.append(
            message(
                "delegated-action",
                "The delegated change was applied.",
                "Use history to review the change.",
            )
        )
    return response(
        data,
        issues=result.issues,
        warnings=notices,
        change_id=result.change.id if result.change else None,
    )


def commit_response(result: gitbatch.CommitResult) -> Envelope:
    if result.ok:
        return response(
            {"status": result.status, "commit": result.commit, "changes": result.changes}
        )
    return failure(result.status, result.reason, result.fix)


def proposal_receipt(proposal: queue.Proposal) -> dict[str, Any]:
    """Keep a decision and its durable identifier independent of the review size."""
    return {
        "id": proposal.id,
        "proposal_id": proposal.id,
        "status": proposal.status.value,
        "applied": proposal.status is queue.ProposalStatus.APPLIED,
        "change_id": proposal.change_id,
        "op": proposal.op,
    }


def proposal_summary(proposal: queue.Proposal) -> dict[str, Any]:
    return {
        "id": proposal.id,
        "status": proposal.status,
        "created": proposal.created,
        "by": proposal.by,
        "op": proposal.op,
        "summary": proposal.summary,
        "review": proposal.review,
        "reason": proposal.reason,
        "change_id": proposal.change_id,
    }


def missing_proposal(proposal_id: str) -> Envelope:
    return failure(
        "unknown-proposal", f"No proposal {proposal_id!r}.", "Run review list --status all."
    )


def typed_records(
    session: Session, type_name: str, keys: tuple[str, ...], purpose: str | None
) -> list[dict[str, Any]]:
    found = find.find(
        session.index, session.registry, "", types=(type_name,), purpose=purpose, limit=50
    )
    records = []
    for hit in found.hits:
        if hit.withheld:
            continue
        note = reader.read_note(
            session.index, session.registry, hit.id or hit.path, depth="meta", purpose=purpose
        )
        if note.ok and not note.withheld:
            fields: dict[str, Any] = {k: note.properties[k] for k in keys if k in note.properties}
            records.append({"title": note.title, "path": note.path, **fields})
    return records


def wikilink(value: str) -> str:
    text = value.strip()
    return text if text.startswith("[[") else f"[[{text}]]"
