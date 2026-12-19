"""Commands that find, read and assemble vault context."""

import datetime as dt
import sqlite3
from typing import Literal

from brain.agency import policy
from brain.app.command import command
from brain.app.session import Session
from brain.attention import alignment, budget
from brain.features.common import handlers
from brain.features.common.responses import read_response, write_response
from brain.index import store
from brain.kernel.access.visibility import LOCKED
from brain.kernel.envelope import Envelope, failure, message, response
from brain.kernel.types import templates
from brain.meaning import store as meaning_store
from brain.meaning.embed import choose as choose_embedder
from brain.read import as_of as historical
from brain.read import context, dashboard, reader
from brain.reason import learning, memory, why
from brain.write import edit

command(
    "find",
    "Find notes by keywords and metadata filters.",
    "find garden --types project",
    confidential_read=True,
)(handlers.search)


@command("types", "List record types or describe one type.", "types task")
def types(session: Session, type_name: str | None = None) -> Envelope:
    definitions = session.registry
    if type_name is None:
        return response(
            {
                "types": [
                    {"name": item.name, "layer": item.layer, "description": item.description}
                    for item in definitions.types.values()
                ]
            }
        )
    if type_name not in definitions:
        return failure("unknown-type", f"Unknown type {type_name!r}.", "Run types to list names.")
    return response(definitions[type_name])


@command(
    "template", "Return a blank record template or JSON schema.", "template task --format json"
)
def template(
    session: Session, type_name: str, *, format: Literal["markdown", "json"] = "markdown"
) -> Envelope:
    if type_name not in session.registry:
        return types(session, type_name)
    typedef = session.registry[type_name]
    content = (
        templates.markdown_template(typedef)
        if format == "markdown"
        else templates.json_schema(typedef)
    )
    return response({"type": type_name, "format": format, "template": content})


@command(
    "read",
    "Read a note at a selected depth.",
    'read "Garden" --depth outline',
    confidential_read=True,
)
def read(
    session: Session,
    ref: str,
    *,
    depth: Literal["meta", "outline", "section", "full"] = "meta",
    section: str | None = None,
    purpose: str | None = None,
    as_of: str | None = None,
    recalled: bool = False,
) -> Envelope:
    if session.mode == "train" or session.recall:
        target = reader.read_note(
            session.index, session.registry, ref, purpose=purpose, access=session.access
        )
        if not target.ok or target.withheld:
            return read_response(target)
        key = learning.recall_key(target.path or ref, purpose or "")
        if not recalled and (session.mode == "train" or key in session.recall):
            return failure(
                "recall-first",
                "Ask for recall before revealing the note.",
                "After the recall attempt, run read with recalled=true.",
            )
    if as_of is not None:
        on = dt.date.fromisoformat(as_of)
        result = historical.read_note(
            session.root,
            session.registry,
            ref,
            on=on,
            depth=depth,
            section=section,
            access=session.access,
            purpose=purpose,
        )
        envelope = read_response(result)
        envelope["data"]["as_of"] = on.isoformat()
        return envelope
    result = reader.read_note(
        session.index,
        session.registry,
        ref,
        depth=depth,
        section=section,
        purpose=purpose,
        access=session.access,
    )
    envelope = read_response(result)
    if result.ok and not result.withheld and result.sensitivity in {"public", "personal"}:
        read_key = result.id or result.path
        if read_key:
            try:
                memory.mark_read(session.root, read_key, dt.date.today())
            except (OSError, sqlite3.Error):
                envelope["warnings"].append(
                    message(
                        "usage-unavailable",
                        "The read succeeded and activity could not be recorded.",
                        "Check vault access if this persists.",
                    )
                )
    return envelope


@command(
    "context",
    "Get cited notes for a question or a current state and goal.",
    'context garden --purpose "plan the week"',
    confidential_read=True,
)
def get_context(  # noqa: PLR0913
    session: Session,
    query: str = "",
    *,
    purpose: str,
    seeds: list[str] | None = None,
    budget: int | None = None,
    train: bool = False,
    current_state: str | None = None,
    goal: str | None = None,
    constraints: str | None = None,
) -> Envelope:
    result = context.context(
        session.index,
        session.registry,
        query,
        purpose=purpose,
        seeds=tuple(seeds or ()),
        budget=budget,
        access=session.access,
        current_state=current_state,
        goal=goal,
        constraints=constraints,
    )
    if not result.ok or not (train or session.mode == "train"):
        return read_response(result)
    prompts = []
    for item in result.items:
        if item.withheld:
            continue
        note = reader.read_note(
            session.index,
            session.registry,
            item.path,
            depth="outline",
            access=session.access,
            purpose=purpose,
        )
        if note.ok and not note.withheld:
            prompts.append(
                {
                    "ref": item.id or item.path,
                    "title": item.title,
                    "headings": [row["heading"] for row in note.outline[:8]],
                    "prompt": f"What can you recall about {item.title}?",
                }
            )
            if session.persistent:
                session.recall.add(learning.recall_key(item.path, purpose))
    return response(
        {
            "mode": "train",
            "instruction": "Ask for recall first, then call read with recalled=true.",
            "purpose": purpose,
            "items": prompts,
        }
    )


@command("why", "Trace the evidence for a claim.", 'why "Water usage"', confidential_read=True)
def explain(
    session: Session, ref: str, *, max_depth: int = 8, purpose: str | None = None
) -> Envelope:
    return read_response(
        why.why(
            session.index,
            session.registry,
            ref,
            max_depth=min(16, max(0, max_depth)),
            purpose=purpose,
            access=session.access,
        )
    )


@command("similar", "Find notes close in meaning to a text.", 'similar "message queues"')
def similar(
    session: Session, text: str, *, limit: int = 10, purpose: str | None = None
) -> Envelope:
    """Notes closest in meaning to `text`, with their similarity."""
    embedder = choose_embedder(session.root) if text.strip() else None
    found = meaning_store.similar(
        session.index,
        session.registry,
        text,
        limit=max(1, min(limit, 50)),
        access=session.access,
        purpose=purpose,
        embedder=embedder,
    )
    catalog = store.catalog_from_index_path(session.root)
    return response(
        {
            "items": [
                {
                    "path": path,
                    "title": entry.title if (entry := catalog.get(path)) else "",
                    "score": score,
                }
                for path, score in found
            ],
            "meaning_backend": embedder.name if embedder else None,
        }
    )


@command(
    "serendipity",
    "Surface a related fading note or graph bridge.",
    "serendipity garden --purpose study",
)
def serendipity(session: Session, query: str, *, purpose: str) -> Envelope:
    now = budget.local_now(policy.settings(session.root, "attention"))
    graph = alignment.Hierarchy(session.index, session.registry, purpose)
    bundle = context.context(session.index, session.registry, query, purpose=purpose)
    if not bundle.ok:
        return read_response(bundle)
    candidates = memory.forget_review(
        session.index,
        session.registry,
        on=now.date(),
        access=LOCKED,
        purpose=purpose,
        limit=len(graph.records),
    )["items"]
    fading = {
        item["path"]: item["activation"] for item in candidates if "fading" in item["reasons"]
    }
    bridges = learning.bridge_scores(graph)
    items = []
    for item in bundle.items:
        if item.withheld or (item.path not in fading and item.path not in bridges):
            continue
        score = (item.score, bridges.get(item.path, 0.0), 1 - fading.get(item.path, 1))
        items.append(
            {
                "key": f"discovery:{item.id or item.path}",
                "weekly_group": "serendipity",
                "score": score,
                "path": item.path,
                "title": item.title,
                "source": "serendipity",
                "reason": "bridge" if item.path in bridges else "fading",
                "bridge_score": bridges.get(item.path, 0.0),
            }
        )
    return response({"items": budget.deliver(session.root, items, now=now)})


@command("due", "List notes due for a learning revisit.", "due", confidential_read=True)
def due(session: Session, *, on: str | None = None, purpose: str | None = None) -> Envelope:
    date = dt.date.fromisoformat(on) if on else dt.date.today()
    graph = alignment.Hierarchy(session.index, session.registry, purpose, session.access)
    return response({"on": date, "items": learning.due(graph, date)})


@command(
    "revisit",
    "Record a learning revisit.",
    "revisit Garden --depth L2",
    edits_ref=True,
    garden="one",
)
def revisit(
    session: Session,
    ref: str,
    *,
    depth: Literal["L0", "L1", "L2", "L3", "L4"],
    on: str | None = None,
    purpose: str | None = None,
) -> Envelope:
    date = dt.date.fromisoformat(on) if on else dt.date.today()
    fields = learning.revisit_fields(depth, date)
    result = write_response(
        edit.revisit(session.unit(), session.registry, ref, fields, by=session.actor)
    )
    if result["ok"]:
        result["data"].update(fields)
    return result


@command(
    "dashboard overview",
    "Show visible record counts and activity from recorded dates.",
    "dashboard overview --days 10",
)
def dashboard_overview(session: Session, *, days: int = 10, end: str | None = None) -> Envelope:
    """Return the first read model for the dashboard."""
    if not 1 <= days <= 90:
        return failure("bad-period", "Days must be between 1 and 90.", "Choose 1 to 90 days.")
    last = dt.date.fromisoformat(end) if end else dt.date.today()
    return response(dashboard.overview(session.index, session.registry, last, days))


@command(
    "dashboard evidence",
    "List the vault fields counted by a dashboard activity cell.",
    "dashboard evidence 2026-12-03 created",
)
def dashboard_activity_evidence(
    session: Session,
    date: str,
    metric: dashboard.ActivityMetric,
    *,
    offset: int = 0,
    limit: int = 20,
) -> Envelope:
    """Explain a dashboard activity cell from the records it counts."""
    if offset < 0 or not 1 <= limit <= 50:
        return failure("bad-page", "Invalid evidence page.", "Use offset >= 0 and limit 1 to 50.")
    return response(
        dashboard.activity_evidence(
            session.index,
            session.registry,
            dt.date.fromisoformat(date),
            metric,
            offset=offset,
            limit=limit,
        )
    )
