"""Commands that start and end a session and summarise its context."""

from typing import Any, Literal
from uuid import uuid4

from brain.agency import configuration, permissions, policy, safeguards
from brain.app import migration
from brain.app.command import command
from brain.app.session import Session
from brain.attention import alignment, budget
from brain.features.common import handlers
from brain.features.common.responses import commit_response, typed_records
from brain.history import gitbatch, observe
from brain.index import rulebook
from brain.kernel.access.visibility import LOCKED
from brain.kernel.envelope import Envelope, failure, response
from brain.kernel.notes.catalog import (
    Catalog,
)
from brain.kernel.validation import date_value
from brain.loop import garden
from brain.onboarding import checklist
from brain.read import find, reader
from brain.reason import learning, predictions
from brain.self import reports
from brain.write import queue


def _seat(session: Session, purpose: str | None) -> dict[str, list[dict[str, Any]]]:
    """What the owner has decided: every visible seat record but the constitution."""
    seat: dict[str, list[dict[str, Any]]] = {}
    for name, typedef in session.registry.types.items():
        if not typedef.seat or name == "constitution":
            continue
        found = find.find(
            session.index, session.registry, "", types=(name,), purpose=purpose, limit=20
        )
        records = []
        for hit in found.hits:
            if hit.withheld:
                continue
            note = reader.read_note(
                session.index, session.registry, hit.id or hit.path, depth="meta", purpose=purpose
            )
            if note.ok and not note.withheld:
                fields: dict[str, Any] = {
                    key: note.properties[key]
                    for key in (
                        "statement",
                        "priority",
                        "why",
                        "looks_like",
                        "target_count",
                        "target_period_days",
                    )
                    if key in note.properties
                }
                records.append({"title": note.title, "path": note.path, **fields})
        seat[name] = sorted(records, key=lambda r: (-int(r.get("priority") or 0), r["title"]))
    return seat


def _onboarding(session: Session) -> dict[str, Any]:
    if not (session.root / "_brain/manifest.json").is_file():
        return {"status": "unconfigured-vault", "next": []}
    return checklist.progress(session.index, session.registry)


def _digest(session: Session, purpose: str | None) -> list[dict[str, Any]]:
    now = budget.local_now(policy.settings(session.root, "attention"))
    graph = alignment.Hierarchy(session.index, session.registry, purpose)
    candidates = []
    onboarding = _onboarding(session)
    if onboarding["next"]:
        item = onboarding["next"][0]
        candidates.append(
            {
                "key": f"onboarding:{item['what']}",
                "source": "onboarding",
                "score": (0, 0),
                "message": item["what"],
            }
        )
    if safeguards.enabled(session.root, "safeguards"):
        candidates.extend(reports.prompts(graph, now.date()))
    for item in learning.due(graph, now.date()):
        candidates.append(
            {
                **item,
                "key": f"revisit:{item['id'] or item['path']}",
                "source": "revisit_due",
                "score": graph.score(item["path"]),
            }
        )
    due = predictions.due_reviews(
        session.index, session.registry, on=now.date(), access=LOCKED, purpose=purpose
    )
    for item in due:
        key = graph.records.get(item["path"], {}).get("id") or item["path"]
        candidates.append(
            {
                **item,
                "key": f"due:{key}",
                "source": "review_due",
                "score": graph.score(item["path"]),
            }
        )
    for path, record in graph.records.items():
        if record["type"] != "task" or record["status"] not in {"todo", "doing"}:
            continue
        due_on = date_value(record.get("due"))
        if due_on is not None and due_on <= now.date():
            candidates.append(
                {
                    "key": f"task:{record['id'] or path}",
                    "source": "task_due",
                    "title": record["title"],
                    "path": path,
                    "due_on": due_on.isoformat(),
                    "score": graph.score(path),
                }
            )
    if session.owner:
        count = len(queue.list_proposals(session.root))
        if count:
            candidates.append(
                {
                    "key": "pending_review",
                    "source": "pending_review",
                    "count": count,
                    "score": (0, 0),
                }
            )
    inbox = sum(
        item["type"] == "capture" and item["status"] == "new" for item in graph.records.values()
    )
    if inbox:
        candidates.append({"key": "inbox", "source": "inbox", "count": inbox, "score": (0, 0)})
    return budget.deliver(session.root, candidates, now=now)


@command("attention digest", "Surface the current attention digest.", "attention digest")
def attention_digest(session: Session, *, purpose: str | None = None) -> Envelope:
    return response({"items": _digest(session, purpose)})


@command("me", "Show the owner's profile: the seat and current portraits.", "me")
def me(session: Session, *, purpose: str | None = None) -> Envelope:
    """The owner's profile as a generated view: what they decided, how they act.

    The seat holds who they want to be; portraits hold who they are by what they do.
    Retired and vetoed portraits are left out. It is a map, never the person.
    """
    keys = ("statement", "status", "confidence", "owner_reply", "review_by", "vetoed")
    portraits = [
        item
        for item in typed_records(session, "portrait", keys, purpose)
        if item.get("status") != "retired" and not item.get("vetoed")
    ]
    profile = typed_records(
        session, "profile", ("name", "preferred_name", "location", "languages"), purpose
    )
    return response(
        {
            "profile": profile[0] if profile else None,
            "seat": _seat(session, purpose),
            "portraits": portraits,
            "limits": safeguards.LIMITATION,
        }
    )


@command(
    "session_start",
    "Observe owner edits and return session context.",
    'session_start --mode normal --topic "garden"',
    warns_unstarted=False,
)
def session_start(
    session: Session,
    *,
    role: str | None = None,
    mode: Literal["normal", "train", "mirror", "migration"] = "normal",
    topic: str | None = None,
    purpose: str | None = None,
) -> Envelope:
    selected = role.strip().casefold() if role is not None else session.role
    role_config = (
        policy.selected_role(session.root, Catalog.scan(session.root), selected)
        if (selected is not None)
        else None
    )
    session.started = False
    session.confidential.revoke()
    if mode == "mirror" and not safeguards.enabled(session.root, "mirror"):
        return failure("feature-off", "Mirror mode is off.", "Enable mirror in self setup.")
    book = rulebook.load(session.root)
    registry = session.registry
    constitution = handlers.constitution_show(session, purpose=purpose)
    if not constitution["ok"]:
        return constitution
    playbooks = (
        handlers.session_records(session, topic, "playbook", ("when", "steps"), purpose, limit=3)
        if topic and topic.strip()
        else []
    )
    preferences = (
        handlers.session_records(
            session, topic, "preference", ("domain", "statement"), purpose, limit=3
        )
        if topic and topic.strip()
        else []
    )
    seat = _seat(session, purpose)
    observation = observe.observe(session.index, registry=registry)
    digest = _digest(session, purpose)
    session.role = selected
    session.garden_remaining = None
    session.garden_receipts.clear()
    session.mode = mode
    session.recall.clear()
    session.started = True
    return response(
        {
            "role": selected,
            "role_policy": policy.visible_role(role_config, purpose) if role_config else None,
            "configuration_review": configuration.contract(),
            "permission_review": permissions.contract(),
            "mode": mode,
            **({"migration_rules": migration.GUIDANCE} if mode == "migration" else {}),
            "mirror_rules": safeguards.MIRROR_RULES if mode == "mirror" else None,
            "types": registry.names(),
            "constitution": constitution["data"],
            "seat": seat,
            "onboarding": {
                **_onboarding(session),
                **(
                    {"first_run": ("Obsidian and onboarding are required before normal use.")}
                    if observation.baseline and (session.root / "_brain/manifest.json").is_file()
                    else {}
                ),
            },
            "playbooks": playbooks,
            "preferences": preferences,
            "attention_digest": digest,
            "latest_garden_report": garden.latest(session.root),
            "review_count": next(
                (item["count"] for item in digest if item["source"] == "pending_review"), 0
            ),
            "inbox_count": next((item["count"] for item in digest if item["source"] == "inbox"), 0),
            "review_due": {
                "items": [item for item in digest if item["source"] == "review_due"],
                "total": sum(item["source"] == "review_due" for item in digest),
            },
            "unobserved_edits": observe.pending_count(
                session.root, index_fresh=session.index.fresh
            ),
            "observed_edits": len(observation.changes),
            "baseline_created": observation.baseline,
            "unknown_previous_versions": len(observation.unknown_before),
            "rulebook": {"version": book.version, "status": book.status},
        },
    )


@command(
    "session_end",
    "End the session with a batched vault commit.",
    "session_end",
    warns_unstarted=False,
)
def session_end(session: Session) -> Envelope:
    session.permission_session = uuid4().hex
    session.permission_task = None
    session.permission_draft = False
    session.permission_paused = False
    session.permission_purpose = None
    session.started = False
    session.mode = "normal"
    session.recall.clear()
    session.confidential.revoke()
    result = gitbatch.session_end(session.index, by=session.actor)
    return commit_response(result)
