"""Commands for self-reports, mirror mode and portraits."""

import datetime as dt
import json
from collections import Counter
from typing import Any, Literal

from brain.agency import policy, safeguards
from brain.app.command import command
from brain.app.session import Session
from brain.attention import alignment, budget
from brain.features.common import handlers
from brain.features.common.responses import read_response, typed_records, wikilink, write_response
from brain.history import changelog
from brain.kernel.envelope import Envelope, failure, json_value, response
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.kernel.notes.catalog import (
    Catalog,
)
from brain.read import reader
from brain.self import reports
from brain.write import create


@command("self report", "Report on recorded observations and activity.", "self report meta")
def self_report(
    session: Session,
    report: Literal["meta", "discrepancy", "self-lens", "sheaths"],
    *,
    start: str | None = None,
    end: str | None = None,
    purpose: str | None = None,
    save: bool = False,
) -> Envelope:
    feature = report.replace("-", "_")
    if not safeguards.enabled(session.root, feature):
        return failure(
            "feature-off",
            "This feature is off for this vault.",
            f"The owner can enable {feature} in self setup.",
        )
    last = dt.date.fromisoformat(end) if end else dt.date.today()
    first = dt.date.fromisoformat(start) if start else last - dt.timedelta(days=6)
    if last < first:
        raise ValueError("Report end must be on or after start.")
    graph = alignment.Hierarchy(session.index, session.registry, purpose, session.access)
    if report == "meta":
        return response(reports.meta(graph, first, last))
    if report == "sheaths":
        return response(reports.cross_layer(graph, first, last))
    if report == "discrepancy":
        result = alignment.report(
            session.index,
            session.registry,
            start=first,
            end=last,
            purpose=purpose,
            access=session.access,
        )
        catalog = Catalog.scan(session.root)
        decisions: Counter[str] = Counter()
        allowed = {
            row["title"].casefold() for row in graph.records.values() if row["type"] == "area"
        }
        for path, item in reports.interval(graph, first, last).items():
            if item["type"] == "decision" and item["status"] in {"decided", "reviewed"}:
                decisions.update(policy.area_keys(session.root, catalog, item, path) & allowed)
        return response(
            {**result, "decisions_by_area": decisions, "limitation": safeguards.LIMITATION}
        )
    if save and (not session.owner or session.access.confidential or purpose is not None):
        return failure(
            "snapshot-scope",
            "Saving requires a local owner using the default visibility.",
            "Run the report locally without unlock or a special purpose.",
        )
    lens = reports.lens(session.root, graph, first, last)
    if not save:
        return response(lens)
    payload = json.dumps(json_value(lens), ensure_ascii=False, sort_keys=True, indent=2)
    return write_response(
        create.create_note(
            session.unit(),
            session.registry,
            {
                "type": "snapshot",
                "title": "Self-lens",
                "kind": "self-lens",
                "period_start": first,
                "period_end": last,
                "sections": {
                    "Snapshot": f"```json\n{payload}\n```",
                    "What this cannot know": safeguards.LIMITATION,
                },
            },
            source=session.actor,
        )
    )


@command("discrepancy", "Compare stated priorities with activity.", "discrepancy")
def discrepancy(
    session: Session,
    *,
    start: str | None = None,
    end: str | None = None,
    purpose: str | None = None,
) -> Envelope:
    return self_report(session, "discrepancy", start=start, end=end, purpose=purpose)


@command("self_lens", "Summarise relationships and activity over a period.", "self_lens --save")
def self_lens(
    session: Session,
    *,
    start: str | None = None,
    end: str | None = None,
    purpose: str | None = None,
    save: bool = False,
) -> Envelope:
    return self_report(session, "self-lens", start=start, end=end, purpose=purpose, save=save)


@command("polarity history", "Show recorded polarity changes.", "polarity history Balance")
def polarity_history(session: Session, ref: str, *, purpose: str | None = None) -> Envelope:
    if not safeguards.enabled(session.root, "polarities"):
        return failure(
            "feature-off", "Polarity history is off.", "Enable polarities in self setup."
        )
    note = reader.read_note(session.index, session.registry, ref, purpose=purpose)
    if not note.ok or note.withheld:
        return read_response(note)
    if note.type != "polarity" or not note.path:
        return failure("wrong-type", "Choose a polarity record.", "Use find --types polarity.")
    return response(
        {
            "changes": reports.polarity(session.root, note.path, note.id),
            "limitation": safeguards.LIMITATION,
        }
    )


@command(
    "mirror",
    "Reflect on a topic using owner-authored sections.",
    "mirror garden --purpose reflection",
)
def mirror(session: Session, topic: str, *, purpose: str, reflected: bool = False) -> Envelope:
    if not safeguards.enabled(session.root, "mirror"):
        return failure("feature-off", "Mirror mode is off.", "Enable mirror in self setup.")
    now = budget.local_now(policy.settings(session.root, "attention"))
    if now.weekday() == 0 and not reflected:
        prompt = budget.deliver(
            session.root,
            [
                {
                    "key": "mirror-you-first",
                    "source": "mirror",
                    "daily_group": "self",
                    "score": (1, 0),
                    "prompt": "What do you see in this topic so far?",
                }
            ],
            now=now,
        )
        return response(
            {
                "rules": safeguards.MIRROR_RULES,
                "items": [],
                "you_first": True,
                "prompt": prompt[0]["prompt"] if prompt else None,
                "limitation": safeguards.LIMITATION,
            }
        )
    graph = alignment.Hierarchy(session.index, session.registry, purpose)
    return response(
        {
            "rules": safeguards.MIRROR_RULES,
            "items": reports.mirror(session.root, graph, topic),
            "limitation": safeguards.LIMITATION,
        }
    )


@command(
    "self setup",
    "Set an optional self-understanding feature (AI requests wait for user confirmation).",
    "self setup mirror --enable",
)
def self_setup(
    session: Session, feature: str, *, enable: bool = False, disable: bool = False
) -> Envelope:
    if feature not in safeguards.FEATURES or enable == disable:
        return failure(
            "bad-feature",
            "Choose a self-understanding feature and enable or disable it.",
            "Use self setup FEATURE --enable or --disable.",
        )
    if not session.owner:
        return handlers.configuration_propose(
            session, {"self": {feature: enable}}, reason=f"Choose the {feature} reflection feature"
        )
    with vault_lock(session.root, by=session.actor):
        values = policy.settings(session.root, "self")
        raw = fileio.read_text(session.root, "_brain/self.yaml")
        values[feature] = enable
        change = changelog.apply_changes(
            session.root,
            op="self_setup",
            by=session.actor,
            files=[
                changelog.FileChange("_brain/self.yaml", raw, json.dumps(values, indent=2) + "\n")
            ],
            consent=session.current().consent,
        )
    return response({"feature": feature, "enabled": enable}, change_id=change.id)


@command("portrait list", "List portraits with evidence and replies.", "portrait list")
def portrait_list(
    session: Session, *, include_retired: bool = False, purpose: str | None = None
) -> Envelope:
    """Every portrait with its status, evidence and the owner's reply."""
    keys = (
        "statement",
        "status",
        "confidence",
        "owner_reply",
        "review_by",
        "vetoed",
        "evidence",
        "against",
        "evidence_reason",
    )
    items = typed_records(session, "portrait", keys, purpose)
    if not include_retired:
        items = [item for item in items if item.get("status") != "retired"]
    return response({"portraits": items})


@command(
    "portrait propose",
    "Propose a portrait with evidence.",
    'portrait propose "Late nights" "You often work late during launch weeks" '
    "--evidence A B C --review-by 2027-01-15 "
    '--evidence-reason "Each log records a late shift"',
)
def portrait_propose(  # noqa: PLR0913
    session: Session,
    title: str,
    statement: str,
    evidence: list[str],
    review_by: str,
    *,
    confidence: float = 0.6,
    against: list[str] | None = None,
    notice: str = "",
    evidence_reason: str = "",
) -> Envelope:
    """Propose who the owner is by what they do, with evidence they can contest."""
    wording = safeguards.portrait_language_issue(statement)
    if wording == "portrait-language":
        return failure(
            "portrait-language",
            "Describe behaviour, not identity.",
            "Start with 'You act as someone who...' or 'You tend to...'.",
        )
    if wording == "portrait-diagnosis":
        return failure(
            "portrait-diagnosis",
            "Portraits never diagnose.",
            "Describe what the owner does, with the records that show it.",
        )
    content: dict[str, Any] = {
        "type": "portrait",
        "title": title,
        "statement": statement,
        "evidence": [wikilink(item) for item in evidence],
        "review_by": review_by,
        "confidence": confidence,
    }
    if against:
        content["against"] = [wikilink(item) for item in against]
    if evidence_reason.strip():
        content["evidence_reason"] = evidence_reason.strip()
    if notice.strip():
        content["body"] = f"## What I notice\n\n{notice.strip()}\n"
    return handlers.write(session, content)


@command(
    "portrait reply",
    "Answer a portrait: agree, contest, veto, retire (owner).",
    'portrait reply "Late nights" contest --text "Only in launch weeks"',
)
def portrait_reply(
    session: Session,
    ref: str,
    answer: Literal["agree", "contest", "veto", "retire"],
    *,
    text: str = "",
) -> Envelope:
    """The owner's answer to a portrait: agree, contest with a reason, veto or retire."""
    steps: list[tuple[str, Any]] = []
    if text.strip():
        steps.append(("owner_reply", text.strip()))
    status = {"agree": "standing", "contest": "contested", "retire": "retired"}.get(answer)
    if status:
        steps.append(("status", status))
    if answer == "veto":
        steps.append(("vetoed", True))
    last = response({"ref": ref, "answer": answer})
    for name, value in steps:
        last = handlers.update_field(session, ref, name, value)
        if not last["ok"]:
            return last
    return last
