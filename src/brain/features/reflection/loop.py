"""Commands that compare goals with activity and review predictions."""

import datetime as dt
import json
from contextlib import suppress
from typing import Any

from brain.app.command import command
from brain.app.session import Session
from brain.attention import alignment
from brain.features.common.responses import read_response, typed_records
from brain.kernel.envelope import Envelope, failure, response
from brain.kernel.io.lock import vault_lock
from brain.loop import gap, garden
from brain.people import resolve as people_resolve
from brain.read import helpers, reader
from brain.reason import application, memory, predictions


@command("gap", "Compare aspirations with recent activity.", "gap --start 2026-11-01")
def gap_report(
    session: Session,
    *,
    start: str | None = None,
    end: str | None = None,
    purpose: str | None = None,
) -> Envelope:
    """Aspirations against recent activity, with evidence."""
    last = dt.date.fromisoformat(end) if end else dt.date.today()
    first = dt.date.fromisoformat(start) if start else last - dt.timedelta(days=29)
    if first > last:
        return failure("bad-period", "Start is after the end date.", "Use an earlier start date.")
    items = gap.gap(
        session.index,
        session.registry,
        start=first,
        end=last,
        access=session.access,
        purpose=purpose,
    )
    return response({"start": first.isoformat(), "end": last.isoformat(), "aspirations": items})


@command(
    "garden plan", "List the gardener's work: splits, links, people, stale facts.", "garden plan"
)
def garden_plan(session: Session, *, budget: int | None = None, due_only: bool = False) -> Envelope:
    """The gardener's work list. Changes nothing."""
    result = garden.plan(
        session.index, session.registry, budget=budget, due_only=due_only, access=session.access
    )
    if session.persistent and session.role == "gardener":
        limit = 0 if due_only and not result["schedule"]["due"] else int(result["budget"])
        with vault_lock(session.root, by=session.actor):
            if session.garden_remaining is not None:
                limit = min(limit, session.garden_remaining)
            session.garden_remaining = limit
            result["remaining_writes"] = limit
    return response(result)


@command("garden report", "Leave the gardener's dated report.", 'garden report "Linked 12 ideas"')
def garden_report(session: Session, text: str) -> Envelope:
    """Leave the gardener's dated report for the owner."""
    if session.persistent and session.role == "gardener":
        with vault_lock(session.root, by=session.actor):
            if session.garden_receipts:
                text = (
                    text.rstrip()
                    + "\n\n### Recorded operations\n\n"
                    + "\n".join(session.garden_receipts)
                )
            path = garden.report(session.root, text, by=session.actor)
            session.garden_remaining = 0
    else:
        path = garden.report(session.root, text, by=session.actor)
    return response({"path": path})


@command(
    "weekly review", "Gather evidence for a seven-day reflection.", "weekly review --end 2026-11-30"
)
def weekly_review(
    session: Session, *, end: str | None = None, purpose: str = "weekly reflection"
) -> Envelope:
    """Collect a seven-day evidence packet for a human-led reflection."""
    last = dt.date.fromisoformat(end) if end else dt.date.today()
    first = last - dt.timedelta(days=6)
    report = gap_report(session, start=first.isoformat(), end=last.isoformat(), purpose=purpose)
    if not report["ok"]:
        return report
    data = report["data"]
    portraits = typed_records(
        session,
        "portrait",
        ("statement", "status", "owner_reply", "vetoed", "evidence", "against", "evidence_reason"),
        purpose,
    )
    return response(
        {
            **data,
            "aspirations": data["aspirations"][:3],
            "portraits": [
                item
                for item in portraits
                if item.get("status") in {"standing", "contested"} and not item.get("vetoed")
            ][:5],
            "due_reviews": predictions.due_reviews(
                session.index, session.registry, on=last, access=session.access, purpose=purpose
            )[:10],
            "latest_garden_report": garden.latest(session.root),
        }
    )


@command(
    "calibration",
    "Score resolved predictions overall and by area.",
    "calibration",
    confidential_read=True,
)
def calibration(session: Session, *, purpose: str | None = None) -> Envelope:
    return response(
        predictions.calibration(
            session.index, session.registry, access=session.access, purpose=purpose
        )
    )


@command(
    "review_due",
    "List predictions and decisions due for review.",
    "review_due",
    confidential_read=True,
)
def review_due(
    session: Session,
    *,
    on: str | None = None,
    purpose: str | None = None,
    limit: int = 20,
) -> Envelope:
    day = dt.date.fromisoformat(on) if on is not None else dt.date.today()
    items = predictions.due_reviews(
        session.index, session.registry, on=day, access=session.access, purpose=purpose
    )
    return response(
        {"on": day.isoformat(), "total": len(items), "items": items[: max(1, min(limit, 200))]}
    )


@command(
    "contradictions",
    "Find structural claim conflicts.",
    "contradictions --limit 10",
    confidential_read=True,
)
def contradictions(session: Session, *, purpose: str | None = None, limit: int = 20) -> Envelope:
    return response(
        memory.contradictions(
            session.index,
            session.registry,
            on=dt.date.today(),
            access=session.access,
            purpose=purpose,
            limit=max(1, min(limit, 200)),
        )
    )


@command(
    "drift",
    "Compare two profile snapshots.",
    'drift "January review" "July review"',
    confidential_read=True,
)
def drift(session: Session, before: str, after: str, *, purpose: str | None = None) -> Envelope:
    snapshots = []
    for ref in (before, after):
        note = reader.read_note(
            session.index,
            session.registry,
            ref,
            access=session.access,
            purpose=purpose,
            depth="section",
            section="Snapshot",
        )
        if not note.ok:
            return read_response(note)
        block = (note.text or "").strip()
        records = None
        if block.startswith("```json\n") and block.endswith("\n```"):
            with suppress(json.JSONDecodeError):
                records = json.loads(block[len("```json\n") : -len("\n```")])
        if (
            note.withheld
            or note.type != "snapshot"
            or note.properties.get("kind") != "profile"
            or not isinstance(records, dict)
            or not all(
                isinstance(record, dict)
                and record.get("type") in memory.PROFILE_TYPES
                and isinstance(record.get("title"), str)
                for record in records.values()
            )
        ):
            return failure(
                "invalid-snapshot",
                "A readable profile snapshot is required.",
                "Pass the ID of a snapshot made with unibrain snapshot.",
            )
        snapshots.append(records)
    return response(
        {"before": before, "after": after, "changes": memory.drift(snapshots[0], snapshots[1])}
    )


@command("alignment", "Report work against goals and values.", "alignment", confidential_read=True)
def alignment_report(
    session: Session,
    *,
    start: str | None = None,
    end: str | None = None,
    purpose: str | None = None,
) -> Envelope:
    last = dt.date.fromisoformat(end) if end else dt.date.today()
    first = dt.date.fromisoformat(start) if start else last - dt.timedelta(days=6)
    return response(
        alignment.report(
            session.index,
            session.registry,
            start=first,
            end=last,
            purpose=purpose,
            access=session.access,
        )
    )


@command(
    "forget review",
    "List fading notes and notes due for review.",
    "forget review --limit 10",
    confidential_read=True,
)
def forget_review(
    session: Session, *, on: str | None = None, purpose: str | None = None, limit: int = 20
) -> Envelope:
    return response(
        memory.forget_review(
            session.index,
            session.registry,
            on=dt.date.fromisoformat(on) if on else dt.date.today(),
            access=session.access,
            purpose=purpose,
            limit=max(1, min(limit, 200)),
        )
    )


@command(
    "resolve_people",
    "Match names to known people; unknown names need the owner's help.",
    'resolve_people "Ali" "Isabel Costa"',
)
def resolve_people(session: Session, names: list[str], *, purpose: str | None = None) -> Envelope:
    """Match names to person records: known, likely, ambiguous, similar or unknown."""
    found = people_resolve.resolve_people(
        session.index, session.registry, names, access=session.access, purpose=purpose
    )
    return response({"names": [item.as_dict() for item in found]})


@command(
    "help_candidates",
    "Find people and cite relevant evidence.",
    'help_candidates "survey design" --purpose "find who can help"',
    confidential_read=True,
)
def help_candidates(session: Session, query: str, *, purpose: str) -> Envelope:
    """Recommend people with relevant citations and recorded connections."""
    bundle, people = helpers.candidates(
        session.index, session.registry, query, purpose=purpose, access=session.access
    )
    issues = [issue for issue in bundle.issues if not people or issue.code != "no-seeds"]
    return response({"items": people, "meaning_backend": bundle.meaning_backend}, issues=issues)


@command(
    "application fit",
    "Score application fit from cited records.",
    "application fit @judgments.json",
    confidential_read=True,
)
def application_fit(
    session: Session, judgments: list[dict[str, Any]], *, purpose: str = "assess application fit"
) -> Envelope:
    """Score application fit against a fixed rubric with visible citations."""
    try:
        return response(
            application.assess(
                session.index, session.registry, judgments, access=session.access, purpose=purpose
            )
        )
    except ValueError as exc:
        return failure("bad-rubric", str(exc), "Use the application fit rubric fields.")
