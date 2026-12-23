"""Deterministic fictional demo vault for the UniBrain City presentation film.

Nothing here comes from the owner's vault. All records, names and notes are
invented for the demo, and every record body is Markdown in the same shape the
City snapshot and record endpoint use.
"""

from __future__ import annotations

import hashlib

TODAY = "2026-12-23"


def make_vault() -> dict:
    records: list[dict] = []
    links: list[dict] = []
    docs: dict[str, dict] = {}
    by_path: dict[str, dict] = {}

    def add(
        path: str,
        title: str,
        kind: str,
        status: str = "",
        *,
        body: str = "",
        tags: list[str] | None = None,
        details: dict | None = None,
        created: str = "2026-09-01",
        updated: str | None = None,
        props: dict | None = None,
    ) -> str:
        record = {
            "path": path,
            "id": "demo:" + path,
            "title": title,
            "type": kind,
            "created": created,
            "updated": updated or created,
            "status": status,
            "revision": hashlib.sha1(path.encode()).hexdigest()[:12],
            "details": details or {},
            "tags": tags or [],
        }
        records.append(record)
        by_path[path] = record
        properties = {
            "id": record["id"],
            "title": title,
            "type": kind,
        }
        if status:
            properties["status"] = status
        if tags:
            properties["tags"] = list(tags)
        for key, value in (details or {}).items():
            properties[key] = value
        if props:
            properties.update(props)
        if not body:
            body = (
                f"A fictional record from the demo vault, kept here to give **{title}** "
                "a place in the city.\n\n## Notes\n\n"
                f"This {kind} is linked to the work around it, so the city can show "
                "how ideas, people and projects gather together."
            )
        docs[path] = {"path": path, "properties": properties, "text": body}
        return path

    def link(src: str, dst: str, relation: str = "related to") -> None:
        assert src in by_path, src
        assert dst in by_path, dst
        links.append(
            {
                "src": src,
                "dst": dst,
                "relation": relation,
                "field": "links",
                "line": None,
                "target": None,
                "heading": None,
            }
        )

    # ------------------------------------------------------------------ projects
    p_city = add(
        "Projects/city-of-becoming.md",
        "City of Becoming",
        "project",
        "doing",
        tags=["unibrain", "design", "city"],
        details={"phase": "Building", "deadline": "2027-03-01"},
        created="2026-08-14",
        updated="2026-12-22",
        props={"deadline": "2027-03-01", "owner": "Maya Chen"},
        body=(
            "A living map of a knowledge vault: every project becomes a tower, every "
            "person a home, every source a library.\n\n## Vision\n\n"
            "The city should make the shape of a life legible at a glance — not a "
            "dashboard of counters, but a place you can wander.\n\n"
            "## Open questions\n\n"
            "- How should a new record arrive in the city?\n"
            "- What does a relationship look like when it moves?"
        ),
    )
    p_room = add(
        "Projects/reading-room.md",
        "Reading Room",
        "project",
        "doing",
        tags=["reading", "design"],
        details={"phase": "Polishing", "deadline": "2027-01-20"},
        created="2026-10-02",
        updated="2026-12-21",
        props={"deadline": "2027-01-20"},
        body=(
            "A calm reading view for original notes, built so a document feels worth "
            "opening.\n\n## Principles\n\n- Typography before chrome\n- Structure before decoration\n- The note stays the hero"
        ),
    )
    p_notes = add(
        "Projects/field-notes.md",
        "Field Notes",
        "project",
        "done",
        tags=["writing"],
        details={"phase": "Shipped", "completed_on": "2026-11-12"},
        created="2026-06-10",
        updated="2026-11-12",
        body="A small practice of writing one honest page after every walk.\n\n## Outcome\n\nTwelve pages, one for each month.",
    )
    p_studio = add(
        "Projects/learning-studio.md",
        "Learning Studio",
        "project",
        "doing",
        tags=["learning"],
        details={"phase": "Planning", "deadline": "2027-04-10"},
        created="2026-09-18",
        updated="2026-12-19",
        body="A slow study of how ideas turn into skill.\n\n## Next\n\nDesign a weekly review ritual.",
    )
    p_quiet = add(
        "Projects/quiet-mornings.md",
        "Quiet Mornings",
        "project",
        "todo",
        tags=["life"],
        details={"phase": "Seed"},
        created="2026-12-01",
        updated="2026-12-18",
        body="A small experiment in beginning the day without a screen.\n\n## Notes\n\nStart with tea and ten minutes of writing.",
    )
    p_garden = add(
        "Projects/garden-notes.md",
        "Garden Notes",
        "project",
        "doing",
        tags=["nature"],
        details={"phase": "Growing"},
        created="2026-04-05",
        updated="2026-10-20",
        body="What grew, what failed, and what returned in the spring.\n\n## This season\n\nThe rosemary survived the winter.",
    )

    # -------------------------------------------------------------------- people
    people = [
        ("maya-chen", "Maya Chen", "Design partner", "2026-12-22", ["Typography", "Cities"], "Maya draws the reading room's layout on paper before it touches a screen.", "Maya keeps a notebook of margins."),
        ("jonas-berg", "Jonas Berg", "Architect", "2026-12-10", ["Public space", "Roof gardens"], "Jonas thinks a good building is a conversation with weather.", "Jonas sketched the first tower model."),
        ("priya-nair", "Priya Nair", "Researcher", "2026-12-15", ["Attention", "Archives"], "Priya studies how people return to their own notes.", "Priya sent three questions about recall."),
        ("elena-vasquez", "Elena Vasquez", "Writer", "2026-12-08", ["Essays", "Memory"], "Elena wrote The Living Archive and reads aloud beautifully.", "Elena prefers long walks before writing."),
        ("theo-martin", "Theo Martin", "Mentor", "2026-11-28", ["Craft", "Woodwork"], "Theo taught me to measure twice and publish slowly.", "Theo keeps a workshop above a bakery."),
        ("samir-ali", "Samir Ali", "Friend", "2026-12-19", ["Walking", "Maps"], "Samir walks cities without a plan and remembers the corners.", "Samir found the pier café."),
        ("aisha-khan", "Aisha Khan", "Collaborator", "2026-12-17", ["Systems", "Teaching"], "Aisha explains hard ideas with small diagrams.", "Aisha co-wrote the calm systems notes."),
        ("lucas-meyer", "Lucas Meyer", "Editor", "2026-12-05", ["Slow tools", "Essays"], "Lucas edits by removing the sentence you were proud of.", "Lucas wrote Slow Tools."),
        ("nora-lindqvist", "Nora Lindqvist", "Illustrator", "2026-12-12", ["Ink", "Botany"], "Nora fills sketchbooks with impossible plants.", "Nora drew the garden map."),
        ("idris-rahman", "Idris Rahman", "Engineer", "2026-12-16", ["Performance", "Geometry"], "Idris makes heavy things feel light.", "Idris measured our first frame times."),
        ("sofia-rossi", "Sofia Rossi", "Curator", "2026-11-30", ["Exhibitions", "Objects"], "Sofia arranges small rooms so people linger.", "Sofia shared the lantern festival plan."),
        ("ben-okafor", "Ben Okafor", "Teacher", "2026-11-18", ["Reading", "History"], "Ben teaches reading as a form of attention.", "Ben recommended the slow reading circle."),
    ]
    pp = {}
    for slug, title, relationship, last_contact, interests, f1, f2 in people:
        path = f"People/{slug}.md"
        pp[slug] = add(
            path,
            title,
            "person",
            "confirmed",
            tags=["people"],
            details={
                "last_contact": last_contact,
                "facts": [f"2026-12-01: {f1}", f"2026-10-12: {f2}"],
            },
            created="2026-05-04",
            updated=last_contact,
            props={
                "relationship": relationship,
                "last_contact": last_contact,
                "interests": interests,
            },
            body=(
                f"**{title}** — {relationship}.\n\n## What I know\n\n- {f1}\n- {f2}\n\n"
                f"They care about {', '.join(interests).lower()}."
            ),
        )

    # ------------------------------------------------------------- organizations
    org_entries = [
        ("atlas-studio", "Atlas Studio", "Design studio for calm software.", ["Design", "Cities"]),
        ("lantern-press", "Lantern Press", "Small press for essays on craft and attention.", ["Publishing", "Essays"]),
        ("northlight-lab", "Northlight Lab", "Independent research studio for humane technology.", ["Research", "Public space"]),
        ("common-ground", "Common Ground", "Neighbourhood reading room and community garden.", ["Community", "Learning"]),
    ]
    oo = {}
    for slug, title, desc, _ in org_entries:
        oo[slug] = add(
            f"Organizations/{slug}.md",
            title,
            "organization",
            "active",
            tags=["organization"],
            props={"kind": "studio" if slug == "atlas-studio" else "organization"},
            body=f"{title}: {desc}",
        )

    # --------------------------------------------------------------------- areas
    aa = {}
    for slug, title, desc in [
        ("craft", "Craft", "Making things carefully with the hands."),
        ("learning", "Learning", "Study, reading and practice."),
        ("health", "Health", "Sleep, walks, food and steady energy."),
        ("relationships", "Relationships", "People worth showing up for."),
    ]:
        aa[slug] = add(
            f"Areas/{slug}.md",
            title,
            "area",
            "active",
            tags=["area"],
            body=f"{title} — {desc}",
        )

    # ------------------------------------------------------------------- sources
    sources = [
        ("the-living-archive", "The Living Archive", "book", "Elena Vasquez", "2024", "reading", "A gentle argument that personal archives should be places we revisit, not graves for old files.", "A personal archive is less a warehouse than a room you learn to walk through again."),
        ("designing-calm-systems", "Designing Calm Systems", "book", "Jonas Berg", "2025", "reading", "Notes on buildings and software that leave room for attention.", "A calm system makes the next step obvious and the rest quiet."),
        ("atlas-of-attention", "Atlas of Attention", "article", "Priya Nair", "2023", "read", "How place shapes what we notice, and how maps can return us to our own work.", "Attention is partly spatial: we return to ideas through places we built."),
        ("notes-on-craft", "Notes on Craft", "book", "Theo Martin", "2021", "read", "Short lessons from a workshop bench about patience and finish.", "Measure twice; publish slowly."),
        ("walkable-worlds", "Walkable Worlds", "article", "Samir Ali", "2020", "read", "Why the best maps invite a detour instead of a route.", "A walkable map leaves room for surprise."),
        ("shape-of-memory", "The Shape of Memory", "podcast", "Maya Chen", "2024", "reading", "A conversation about notebooks, margins and remembering in public.", "Memory likes a margin to write in."),
        ("slow-tools", "Slow Tools", "article", "Lucas Meyer", "2022", "read", "An essay on software that stays out of the way.", "The best tool is the one you forget you are holding."),
    ]
    ss = {}
    for slug, title, source_kind, author, year, status, summary, quote in sources:
        ss[slug] = add(
            f"Sources/{slug}.md",
            title,
            "source",
            source_kind,
            tags=["source", source_kind],
            details={"kind": source_kind, "year": year},
            created="2026-03-12",
            updated="2026-12-14",
            props={"kind": source_kind, "author": author, "year": year},
            body=(
                f"*{title}* by {author} ({year}).\n\n## Summary\n\n{summary}\n\n"
                f"> {quote}\n\n## Notes\n\nRead slowly. Keep the sentences that open a door."
            ),
        )

    # --------------------------------------------------------------------- ideas
    ideas = [
        ("rooms-that-remember", "Rooms that remember", "principle", "Every record should keep a trace of the last time you returned to it.", "doing"),
        ("a-map-that-breathes", "A map that breathes", "plan", "The city should move gently while still, like a harbour at dusk.", "doing"),
        ("reading-as-wandering", "Reading as wandering", "principle", "Let links be paths, not interruptions.", "open"),
        ("slow-knowledge", "Slow knowledge", "question", "What if a vault rewarded returning more than capturing?", "open"),
        ("little-lights", "Little lights", "plan", "Recent edits light the windows at night.", "done"),
        ("margins-as-conversation", "Margins as conversation", "question", "Could a note leave room for a second voice in the margin?", "open"),
        ("calm-software", "Calm software", "principle", "Quiet defaults, clear edges, no urgency where none exists.", "doing"),
        ("a-library-with-weather", "A library with weather", "plan", "Day and night as moods for the same room.", "open"),
        ("paths-worth-taking", "Paths worth taking", "spark", "Show the routes between two thoughts, not just the link.", "open"),
        ("notes-that-answer-back", "Notes that answer back", "question", "Can a record surface the questions it still leaves open?", "open"),
        ("the-city-grows-with-you", "The city grows with you", "plan", "New ideas open new lots before the island ever widens.", "doing"),
        ("a-desk-by-the-window", "A desk by the window", "spark", "Reading views should feel like a seat with good light.", "open"),
        ("quiet-onboarding", "Quiet onboarding", "plan", "Teach the city by letting people walk it once.", "open"),
        ("small-rituals", "Small rituals", "principle", "A weekly review is a route through your own neighbourhood.", "open"),
        ("lantern-parade", "Lantern parade", "spark", "Celebrate finished projects with a festival on the waterfront.", "open"),
        ("the-map-is-not-the-place", "The map is not the place", "question", "A city invites you back to the notes themselves.", "open"),
    ]
    for slug, title, idea_kind, line, status in ideas:
        add(
            f"Ideas/{slug}.md",
            title,
            "idea",
            status,
            tags=["idea", idea_kind],
            details={"date": "2026-11-20"},
            created="2026-11-20",
            updated="2026-12-18",
            props={"kind": idea_kind, "date": "2026-11-20"},
            body=f"{line}\n\n## Notes\n\nA working thought for the City of Becoming.",
        )

    # ----------------------------------------------------------------- playbooks
    playbooks = [
        ("how-to-read-a-source", "How to read a source", "Read once for shape, once for questions, once for the sentence worth keeping."),
        ("weekly-garden-loop", "Weekly garden loop", "Walk the open tasks, return to one source and tend one relationship."),
        ("capture-before-it-leaves", "Capture before it leaves", "Write the smallest true version first; shape it later."),
    ]
    pb = {}
    for slug, title, description in playbooks:
        pb[slug] = add(
            f"Playbooks/{slug}.md",
            title,
            "playbook",
            "active",
            tags=["playbook"],
            props={"date": "2026-11-02"},
            body=f"**{title}**\n\n{description}\n\n1. Begin small\n2. Return often\n3. Keep what helps",
        )

    # --------------------------------------------------------------------- notes
    showcase_body = """The old panel treated a note like a drawer: open it, dump the text, close it. A reading room does the opposite. It gives a document a place to breathe.

## Why this room exists

UniBrain already keeps every record as a plain Markdown note in your vault. What it lacked was a way to *encounter* that note again: its structure, its rhythm, the connections that make it worth returning to.

- **A proper header** — type, path, words and reading time, with frontmatter as tidy record details.
- **A real document** — headings, lists, quotes, tables and links, not one wall of raw text.
- **A way through** — section navigation, reading progress, and a text-size control for long sittings.

> [!note] From the archive
> The city is a map. The reading room is where the map turns back into thought.

## What belongs here

Every note in the vault can open here. A project brief, a book highlight, a conversation, a decision — each keeps its own voice.

- [x] Open a record from the city
- [x] Fetch the original note, read-only
- [x] Make the document feel worth reading
- [ ] Return tomorrow and read it again

### Connections are part of the page

Mentions become stepping stones. Links to [[Maya Chen]], [[City of Becoming]], and [[The Living Archive]] stay visible while reading, so one thought can lead to the next.

| Layer | What it holds | Why it matters |
| :--- | :--- | :--- |
| City | Buildings and routes | See the shape of your knowledge |
| Reading room | The original note | Stay with one idea |

## A quiet interface

Good reading tools should disappear. One column, generous space, and a little restraint:

> We shape our tools, and afterwards our tools shape us.

When a note changes in the vault, the open page updates in place. When a record disappears, the room closes quietly. Nothing is written back.

---

*Written for the City of Becoming — December 2026.*
"""
    n_room = add(
        "Notes/a-room-that-reads-with-you.md",
        "A Room That Reads With You",
        "note",
        "active",
        tags=["design", "reading", "city"],
        details={"date": "2026-12-18"},
        created="2026-12-18",
        updated="2026-12-22",
        props={
            "date": "2026-12-18",
            "project": "City of Becoming",
            "tags": ["design", "reading", "city"],
        },
        body=showcase_body,
    )
    add(
        "Notes/atlas-interface-notes.md",
        "Atlas interface notes",
        "note",
        "active",
        tags=["design"],
        details={"date": "2026-12-09"},
        created="2026-12-09",
        updated="2026-12-17",
        props={"date": "2026-12-09", "project": "City of Becoming"},
        body=(
            "## Working notes\n\nA map should answer *where am I* before *what is here*.\n\n"
            "- Keep labels short and calm\n- Let light show what changed recently\n- Never hide the document behind a raw dump"
        ),
    )
    add(
        "Notes/the-reading-view-spec.md",
        "The reading view spec",
        "note",
        "active",
        tags=["design", "spec"],
        details={"date": "2026-12-12"},
        props={"date": "2026-12-12"},
        body=(
            "## Requirements\n\n1. Render note Markdown safely\n2. Show metadata as chips\n"
            "3. Keep reading progress visible\n4. Refresh in place when the note changes"
        ),
    )
    add(
        "Notes/why-cities-work.md",
        "Why cities work as memory palaces",
        "note",
        "active",
        tags=["cities", "memory"],
        details={"date": "2026-11-04"},
        props={"date": "2026-11-04"},
        body="## A place for everything\n\nWe remember where things are before we remember what they are called. A city gives every record an address you can return to.",
    )
    add(
        "Notes/demo-vault-manifest.md",
        "Demo vault manifest",
        "note",
        "active",
        tags=["demo"],
        details={"date": "2026-12-20"},
        props={"date": "2026-12-20"},
        body="## About this vault\n\nThis is a fictional vault made for the UniBrain City presentation film. Every person, project and note here is invented.",
    )
    for i, (title, line) in enumerate(
        [
            ("A note on margins", "Margins are where the reader answers back."),
            ("Window seats", "The best reading seats face a little weather."),
            ("On returning", "A vault is measured in returns, not captures."),
            ("Small maps", "A good map fits on one page and still invites a detour."),
        ],
        1,
    ):
        add(
            f"Notes/note-{i}.md",
            title,
            "note",
            "active",
            tags=["writing"],
            details={"date": f"2026-10-0{i}"},
            props={"date": f"2026-10-0{i}"},
            body=f"## {title}\n\n{line}\n\nA small thought kept for later.",
        )

    add(
        "Documents/city-atlas-spec.md",
        "City Atlas spec",
        "document",
        "active",
        tags=["spec"],
        details={"date": "2026-09-22"},
        props={"date": "2026-09-22"},
        body="## Purpose\n\nDescribe how records become buildings, floors and routes in UniBrain City.",
    )
    add(
        "Documents/reading-room-rfc.md",
        "Reading Room RFC",
        "document",
        "active",
        tags=["spec"],
        details={"date": "2026-12-02"},
        props={"date": "2026-12-02"},
        body="## Summary\n\nReplace the raw record dump with a dedicated reading view for original notes.",
    )

    # -------------------------------------------------------------------- claims
    claims = [
        ("place-aids-recall", "Place aids recall", 0.86, "A map of knowledge is easier to remember than a list."),
        ("calm-tools-last", "Calm tools get used longer", 0.78, "Tools that ask for less attention are returned to more often."),
        ("links-are-paths", "Links are paths, not interruptions", 0.72, "Relationships read best when they invite a walk."),
        ("notes-need-return", "Notes need return, not just capture", 0.9, "The value of a note grows when it is revisited."),
        ("light-shows-change", "Light shows change", 0.66, "Recent edits are easier to notice as light than as badges."),
        ("reading-is-spatial", "Reading is spatial", 0.74, "Readers remember where an idea sat on the page."),
        ("small-rituals-compound", "Small rituals compound", 0.82, "A weekly loop beats an annual overhaul."),
        ("fictional-demo-teaches", "A fictional demo teaches faster", 0.69, "Clear invented examples show a system without exposing a real life."),
    ]
    for slug, title, confidence, line in claims:
        add(
            f"Claims/{slug}.md",
            title,
            "claim",
            "standing",
            tags=["claim"],
            details={"confidence": confidence, "date": "2026-11-11"},
            props={"confidence": confidence, "date": "2026-11-11"},
            body=f"## Claim\n\n{line}\n\n*Confidence: {round(confidence * 100)}%.*",
        )

    # ------------------------------------------------------------------ decisions
    decisions = [
        ("open-buildings", "Open buildings as living blueprints", ["A static panel", "Exploded floors", "A separate window"], "Exploded floors", "It makes a project's structure visible before reading a single row."),
        ("read-only-city", "Keep the city read-only", ["Read and write in the city", "Read-only city, edit in UniBrain"], "Read-only city, edit in UniBrain", "The city is for seeing and remembering; writing stays with the vault engine."),
        ("reading-room-over-dump", "Give notes a reading room", ["Keep the raw text dump", "Add a dedicated reading view"], "Add a dedicated reading view", "A document deserves typography, structure and calm."),
        ("demo-vault-for-film", "Use a fictional vault for the film", ["Record the real vault", "Use invented demo records"], "Use invented demo records", "A presentation can show every feature without exposing private notes."),
        ("one-island-growth", "Grow on one continuous island", ["Separate waterfront annex", "One expanding island"], "One expanding island", "The city should feel like one place as it grows."),
    ]
    dd = {}
    for slug, title, options, choice, reason in decisions:
        dd[slug] = add(
            f"Decisions/{slug}.md",
            title,
            "decision",
            "standing",
            tags=["decision"],
            details={"choice": choice, "options": options, "date": "2026-12-06"},
            props={"choice": choice, "options": options, "reason": reason, "date": "2026-12-06"},
            body=f"## Decision\n\n**Chosen:** {choice}\n\n## Why\n\n{reason}\n\n## Options considered\n\n" + "\n".join(f"- {o}" for o in options),
        )

    # ---------------------------------------------------------------- predictions
    predictions = [
        ("reading-room-daily", "The reading room becomes the daily entry point", 0.78, "2027-03-01"),
        ("city-helps-return", "The city brings people back to old notes", 0.72, "2027-02-15"),
        ("fictional-demos-spread", "Fictional demo vaults become the norm for tours", 0.64, "2027-06-01"),
    ]
    for slug, title, probability, resolve_by in predictions:
        add(
            f"Predictions/{slug}.md",
            title,
            "prediction",
            "open",
            tags=["forecast"],
            details={"probability": probability, "resolve_by": resolve_by},
            props={"probability": probability, "resolve_by": resolve_by},
            body=f"## Forecast\n\n*Chance: {round(probability * 100)}%.* Check again on {resolve_by}.",
        )

    # --------------------------------------------------------------- opportunities
    opportunities = [
        ("northlight-residency", "Residency at Northlight Lab", "Northlight Lab", "2027-02-01", "Applying"),
        ("lantern-exhibition", "Lantern Press exhibition", "Lantern Press", "2027-01-15", "Invited"),
        ("reading-circle", "Slow reading circle at Common Ground", "Common Ground", "2027-01-08", "Planning"),
    ]
    for slug, title, provider, deadline, stage in opportunities:
        add(
            f"Opportunities/{slug}.md",
            title,
            "opportunity",
            "open",
            tags=["opportunity"],
            details={"deadline": deadline},
            props={"provider": provider, "deadline": deadline, "stage": stage},
            body=f"## Offer\n\n{title}, offered by {provider}.\n\n**Deadline:** {deadline}",
        )

    # ---------------------------------------------------------------------- tasks
    tasks = [
        ("draft-reading-layout", "Draft reading room layout", "todo", "2026-12-30", p_room),
        ("polish-reader-typography", "Polish reader typography", "doing", "2026-12-29", p_room),
        ("write-city-tour", "Write the city tour script", "doing", "2026-12-28", p_city),
        ("measure-frame-pacing", "Measure frame pacing", "done", "2026-12-16", p_city),
        ("film-demo-vault", "Record the demo vault film", "doing", "2027-01-05", p_city),
        ("send-notes-to-maya", "Send reading notes to Maya", "todo", "2026-12-27", p_room),
        ("review-slow-tools", "Review Slow Tools essay", "todo", "2027-01-03", p_studio),
        ("outline-learning-loop", "Outline the weekly learning loop", "todo", "2027-01-06", p_studio),
        ("plan-quiet-routine", "Plan a quiet morning routine", "todo", "2027-01-02", p_quiet),
        ("buy-notebook", "Buy a new garden notebook", "done", "2026-11-20", p_garden),
        ("order-seeds", "Order spring seeds", "todo", "2027-02-10", p_garden),
        ("archive-field-pages", "Archive the field pages", "done", "2026-11-12", p_notes),
        ("sketch-pier-cafe", "Sketch the pier café", "done", "2026-10-18", p_city),
        ("ask-priya-about-recall", "Ask Priya about recall", "todo", "2027-01-04", p_city),
        ("book-the-residency-call", "Book the residency call", "doing", "2026-12-30", p_studio),
        ("clean-city-labels", "Clean up city labels", "done", "2026-12-19", p_city),
        ("test-night-lights", "Test night lights", "done", "2026-12-20", p_city),
        ("draft-garden-map", "Draft the garden map", "doing", "2027-01-09", p_garden),
        ("write-reading-rfc", "Write the reading room RFC", "done", "2026-12-02", p_room),
        ("send-invite-samir", "Send walking invite to Samir", "todo", "2027-01-07", p_quiet),
        ("cancel-old-poster", "Print the old poster", "dropped", "2026-11-01", p_notes),
        ("rethink-archive-folder", "Reorganize the archive folder", "todo", "2027-01-12", p_city),
        ("prepare-demo-script", "Prepare demo narration beats", "doing", "2026-12-27", p_city),
        ("walk-the-island", "Walk the whole island", "todo", "2027-01-10", p_city),
    ]
    tt = {}
    for slug, title, status, due, project in tasks:
        path = f"Tasks/{slug}.md"
        tt[slug] = add(
            path,
            title,
            "task",
            status,
            tags=["task"],
            details={"due": due},
            created="2026-10-10",
            updated="2026-12-21",
            props={"due": due, "reason": "Keeps the City of Becoming moving."},
            body=f"## Task\n\n**{title}**\n\nDue {due}. Part of the work around the city.",
        )

    # -------------------------------------------------------- moments / journal
    months = [f"2026-{m:02d}" for m in range(1, 13)]
    for i, month in enumerate(months, 1):
        add(
            f"Journal/{month}-page.md",
            f"{month} page",
            "journal",
            "calm",
            tags=["journal"],
            details={"date": f"{month}-14", "energy": 3},
            created=f"{month}-14",
            updated=f"{month}-14",
            props={"date": f"{month}-14", "energy": 3},
            body=f"## {month}\n\nA short page from the middle of the month: tea, a walk, one thing finished and one thing left open.",
        )
    events = [
        ("lantern-planning", "Lantern planning evening", "2026-12-12", "Common Ground"),
        ("design-walk", "Design walk along the harbour", "2026-11-21", "The piers"),
        ("studio-open-day", "Atlas Studio open day", "2026-10-09", "Atlas Studio"),
        ("reading-evening", "Winter reading evening", "2026-12-19", "Common Ground"),
    ]
    for slug, title, date, place in events:
        add(
            f"Events/{slug}.md",
            title,
            "event",
            "past",
            tags=["event"],
            details={"date": date},
            props={"date": date, "place": place},
            body=f"## {title}\n\nAt {place} on {date}. Good company, a little rain, and a page of notes afterward.",
        )
    conversations = [
        ("maya-on-margins", "Maya on margins", "2026-12-22", pp["maya-chen"]),
        ("priya-on-attention", "Priya on attention", "2026-12-15", pp["priya-nair"]),
        ("theo-on-craft", "Theo on craft", "2026-11-28", pp["theo-martin"]),
        ("ben-on-reading", "Ben on slow reading", "2026-11-18", pp["ben-okafor"]),
    ]
    cc = {}
    for slug, title, date, _person in conversations:
        cc[slug] = add(
            f"Conversations/{slug}.md",
            title,
            "conversation",
            "past",
            tags=["conversation"],
            details={"date": date},
            props={"date": date},
            body=f"## {title}\n\nA conversation on {date}. One idea stayed long after the tea went cold.",
        )
    actions = [
        ("harbour-walk", "Walked the harbour at dusk", "2026-12-12"),
        ("wrote-first-page", "Wrote the first page by hand", "2026-11-08"),
        ("built-city-model", "Built the first city model", "2026-09-15"),
        ("planted-rosemary", "Planted rosemary on the balcony", "2026-04-20"),
    ]
    aa2 = {}
    for slug, title, date in actions:
        aa2[slug] = add(
            f"Actions/{slug}.md",
            title,
            "action",
            "done",
            tags=["action"],
            details={"date": date},
            props={"date": date},
            body=f"## {title}\n\n{date}. A small thing done, worth remembering.",
        )
    arising = [
        ("calm-before-filming", "Calm before filming", "2026-12-22", "calm", 3),
        ("joy-at-open-day", "Joy at the open day", "2026-10-09", "joy", 4),
        ("worry-about-time", "Worry about time", "2026-12-04", "worry", 2),
        ("relief-after-show", "Relief after the reading", "2026-12-19", "relief", 4),
    ]
    for slug, title, date, feeling, intensity in arising:
        add(
            f"Feelings/{slug}.md",
            title,
            "arising",
            feeling,
            tags=["feeling"],
            details={"date": date, "intensity": intensity},
            props={"date": date, "intensity": intensity},
            body=f"## {title}\n\n{date}. A feeling passed through, noticed and named.",
        )

    # --------------------------------------------------- home / values / captures
    add(
        "Me/goals.md",
        "Make UniBrain feel alive",
        "goal",
        "active",
        tags=["goal"],
        details={"phase": "Building", "deadline": "2027-03-01"},
        props={"phase": "Building", "deadline": "2027-03-01"},
        body="## Goal\n\nBuild a place for a knowledge vault that feels alive, legible and calm.",
    )
    add(
        "Me/goal-deep-reading.md",
        "Read more deeply",
        "goal",
        "active",
        tags=["goal"],
        details={"phase": "Ongoing"},
        props={"phase": "Ongoing"},
        body="## Goal\n\nReturn to a few sources instead of skimming many.",
    )
    add(
        "Me/value-attention.md",
        "Attention",
        "value",
        "active",
        tags=["value"],
        body="## Value\n\nProtect the conditions for noticing what matters.",
    )
    add(
        "Me/value-craft.md",
        "Craft",
        "value",
        "active",
        tags=["value"],
        body="## Value\n\nMake small things carefully enough that they feel whole.",
    )
    add(
        "Me/value-honesty.md",
        "Honesty",
        "value",
        "active",
        tags=["value"],
        body="## Value\n\nKeep the map honest about what is known and what is still a guess.",
    )
    add(
        "Me/aspiration-studio.md",
        "A studio of one's own",
        "aspiration",
        "active",
        tags=["aspiration"],
        body="## Hope\n\nA quiet room, good light and work worth returning to.",
    )
    add(
        "Me/aspiration-lasting-work.md",
        "A body of work that lasts",
        "aspiration",
        "active",
        tags=["aspiration"],
        body="## Hope\n\nMake a few things that keep helping people after the launch.",
    )
    add(
        "Me/portrait-patient-builder.md",
        "The patient builder",
        "portrait",
        "active",
        tags=["portrait"],
        body="## Portrait\n\nSomeone who returns to the same table, sharpens the same tool and lets the work accumulate.",
    )
    for i, (title, status) in enumerate(
        [
            ("Quote from a harbour bench", "new"),
            ("Idea from the train", "new"),
            ("Reading list from Sofia", "new"),
            ("Voice note on calm software", "filed"),
        ],
        1,
    ):
        add(
            f"Inbox/capture-{i}.md",
            title,
            "capture",
            status,
            tags=["inbox"],
            details={"date": "2026-12-21"},
            props={"date": "2026-12-21"},
            body=f"## Captured\n\n{title}. Still waiting for a place in the city.",
        )

    # --------------------------------------------------------------------- links
    # City of Becoming core cluster
    for target, rel in [
        (p_room, "part of"),
        (pp["maya-chen"], "led with"),
        (pp["jonas-berg"], "advised by"),
        (pp["idris-rahman"], "built with"),
        (ss["the-living-archive"], "informed by"),
        (ss["designing-calm-systems"], "informed by"),
        (dd["open-buildings"], "decided"),
        (dd["read-only-city"], "decided"),
        (dd["one-island-growth"], "decided"),
        (n_room, "mentions"),
        (pb["weekly-garden-loop"], "uses"),
        (oo["atlas-studio"], "hosted at"),
    ]:
        link(p_city, target, rel)
    # Reading room cluster
    for target, rel in [
        (p_city, "part of"),
        (n_room, "designs"),
        (pp["maya-chen"], "reviewed by"),
        (ss["shape-of-memory"], "inspired by"),
        (ss["notes-on-craft"], "inspired by"),
        (dd["reading-room-over-dump"], "decided"),
        (tt["draft-reading-layout"], "has task"),
        (tt["polish-reader-typography"], "has task"),
        (tt["write-reading-rfc"], "completed"),
        (tt["send-notes-to-maya"], "has task"),
        (pp["ben-okafor"], "discussed with"),
    ]:
        link(p_room, target, rel)
    for target, rel in [
        (pp["maya-chen"], "mentions"),
        (p_city, "written for"),
        (ss["the-living-archive"], "draws on"),
        (p_room, "shapes"),
        ("Ideas/rooms-that-remember.md", "connects to"),
        ("Ideas/a-desk-by-the-window.md", "connects to"),
    ]:
        link(n_room, target, rel)
    # other projects
    for target, rel in [
        (pp["samir-ali"], "walked with"),
        (tt["archive-field-pages"], "has task"),
        (ss["walkable-worlds"], "informed by"),
        ("Notes/note-1.md", "mentions"),
    ]:
        link(p_notes, target, rel)
    for target, rel in [
        (pp["aisha-khan"], "works with"),
        (pp["ben-okafor"], "learns from"),
        (ss["atlas-of-attention"], "informed by"),
        (tt["review-slow-tools"], "has task"),
        (tt["outline-learning-loop"], "has task"),
        (pb["how-to-read-a-source"], "uses"),
    ]:
        link(p_studio, target, rel)
    for target, rel in [
        (pp["samir-ali"], "shared with"),
        (tt["plan-quiet-routine"], "has task"),
        (tt["send-invite-samir"], "has task"),
        (sc if False else "Notes/note-3.md", "mentions"),
    ]:
        link(p_quiet, target, rel)
    for target, rel in [
        (pp["nora-lindqvist"], "illustrated by"),
        (tt["buy-notebook"], "completed"),
        (tt["order-seeds"], "has task"),
        (tt["draft-garden-map"], "has task"),
        (aa2["planted-rosemary"], "includes"),
    ]:
        link(p_garden, target, rel)
    # people to organizations and areas
    for person_slug, org_slug, area_slug in [
        ("maya-chen", "atlas-studio", "craft"),
        ("jonas-berg", "northlight-lab", "craft"),
        ("priya-nair", "northlight-lab", "learning"),
        ("elena-vasquez", "lantern-press", "craft"),
        ("theo-martin", "common-ground", "learning"),
        ("samir-ali", "common-ground", "relationships"),
        ("aisha-khan", "atlas-studio", "learning"),
        ("lucas-meyer", "lantern-press", "craft"),
        ("nora-lindqvist", "atlas-studio", "craft"),
        ("idris-rahman", "northlight-lab", "craft"),
        ("sofia-rossi", "common-ground", "relationships"),
        ("ben-okafor", "common-ground", "learning"),
    ]:
        link(pp[person_slug], oo[org_slug], "works with")
        link(pp[person_slug], aa[area_slug], "part of")
    # sources to ideas/claims/projects
    for source_slug, claim_slug, idea_slug in [
        ("the-living-archive", "notes-need-return", "slow-knowledge"),
        ("designing-calm-systems", "calm-tools-last", "calm-software"),
        ("atlas-of-attention", "reading-is-spatial", "reading-as-wandering"),
        ("notes-on-craft", "small-rituals-compound", "a-desk-by-the-window"),
        ("walkable-worlds", "links-are-paths", "paths-worth-taking"),
        ("shape-of-memory", "place-aids-recall", "rooms-that-remember"),
        ("slow-tools", "calm-tools-last", "quiet-onboarding"),
    ]:
        link(ss[source_slug], f"Claims/{claim_slug}.md", "supports")
        link(ss[source_slug], f"Ideas/{idea_slug}.md", "inspired")
    for source_slug, person_slug in [
        ("the-living-archive", "elena-vasquez"),
        ("designing-calm-systems", "jonas-berg"),
        ("atlas-of-attention", "priya-nair"),
        ("notes-on-craft", "theo-martin"),
        ("walkable-worlds", "samir-ali"),
        ("shape-of-memory", "maya-chen"),
        ("slow-tools", "lucas-meyer"),
    ]:
        link(ss[source_slug], pp[person_slug], "by")
    # notes to people / ideas
    link("Notes/atlas-interface-notes.md", pp["maya-chen"], "shared with")
    link("Notes/the-reading-view-spec.md", p_room, "specifies")
    link("Notes/why-cities-work.md", p_city, "informs")
    link("Notes/why-cities-work.md", pp["jonas-berg"], "discussed with")
    link("Notes/demo-vault-manifest.md", p_city, "belongs to")
    # ideas to projects
    for idea_slug, project_path in [
        ("rooms-that-remember", p_city),
        ("a-map-that-breathes", p_city),
        ("little-lights", p_city),
        ("the-city-grows-with-you", p_city),
        ("lantern-parade", p_city),
        ("reading-as-wandering", p_room),
        ("a-desk-by-the-window", p_room),
        ("slow-knowledge", p_studio),
        ("quiet-onboarding", p_studio),
        ("small-rituals", p_studio),
    ]:
        link(f"Ideas/{idea_slug}.md", project_path, "shapes")
    # claims to decisions/projects
    link("Claims/place-aids-recall.md", p_city, "supports")
    link("Claims/links-are-paths.md", p_room, "supports")
    link("Claims/notes-need-return.md", p_room, "supports")
    link("Claims/fictional-demo-teaches.md", dd["demo-vault-for-film"], "supports")
    link("Claims/light-shows-change.md", p_city, "supports")
    # tasks to people
    link(tt["send-notes-to-maya"], pp["maya-chen"], "to")
    link(tt["ask-priya-about-recall"], pp["priya-nair"], "to")
    link(tt["send-invite-samir"], pp["samir-ali"], "to")
    link(tt["book-the-residency-call"], oo["northlight-lab"], "with")
    link(tt["prepare-demo-script"], pp["maya-chen"], "with")
    # decisions to people/orgs
    link(dd["open-buildings"], pp["jonas-berg"], "advised by")
    link(dd["reading-room-over-dump"], pp["maya-chen"], "reviewed by")
    link(dd["reading-room-over-dump"], "Notes/the-reading-view-spec.md", "informed by")
    link(dd["demo-vault-for-film"], pp["maya-chen"], "agreed with")
    # predictions to projects
    link("Predictions/reading-room-daily.md", p_room, "about")
    link("Predictions/city-helps-return.md", p_city, "about")
    link("Predictions/fictional-demos-spread.md", p_city, "about")
    # opportunities to orgs/people
    link("Opportunities/northlight-residency.md", oo["northlight-lab"], "from")
    link("Opportunities/northlight-residency.md", pp["priya-nair"], "contact")
    link("Opportunities/lantern-exhibition.md", oo["lantern-press"], "from")
    link("Opportunities/lantern-exhibition.md", pp["elena-vasquez"], "contact")
    link("Opportunities/reading-circle.md", oo["common-ground"], "from")
    link("Opportunities/reading-circle.md", pp["ben-okafor"], "contact")
    # events & conversations
    link("Events/lantern-planning.md", oo["common-ground"], "at")
    link("Events/lantern-planning.md", pp["sofia-rossi"], "with")
    link("Events/lantern-planning.md", p_city, "about")
    link("Events/design-walk.md", pp["samir-ali"], "with")
    link("Events/design-walk.md", p_city, "about")
    link("Events/design-walk.md", aa["craft"], "part of")
    link("Events/studio-open-day.md", oo["atlas-studio"], "at")
    link("Events/studio-open-day.md", p_room, "about")
    link("Events/reading-evening.md", pp["ben-okafor"], "with")
    link("Events/reading-evening.md", p_room, "about")
    link("Conversations/maya-on-margins.md", pp["maya-chen"], "with")
    link("Conversations/maya-on-margins.md", p_room, "about")
    link("Conversations/priya-on-attention.md", pp["priya-nair"], "with")
    link("Conversations/priya-on-attention.md", ss["atlas-of-attention"], "about")
    link("Conversations/theo-on-craft.md", pp["theo-martin"], "with")
    link("Conversations/theo-on-craft.md", ss["notes-on-craft"], "about")
    link("Conversations/ben-on-reading.md", pp["ben-okafor"], "with")
    link("Conversations/ben-on-reading.md", p_studio, "about")
    # actions
    link("Actions/harbour-walk.md", p_quiet, "supports")
    link("Actions/wrote-first-page.md", p_notes, "part of")
    link("Actions/built-city-model.md", p_city, "part of")
    link("Actions/planted-rosemary.md", p_garden, "part of")
    # feelings
    link("Feelings/calm-before-filming.md", p_city, "about")
    link("Feelings/joy-at-open-day.md", "Events/studio-open-day.md", "about")
    link("Feelings/worry-about-time.md", p_city, "about")
    link("Feelings/relief-after-show.md", "Events/reading-evening.md", "about")
    # playbooks to projects
    link(pb["how-to-read-a-source"], p_studio, "used by")
    link(pb["weekly-garden-loop"], p_city, "used by")
    link(pb["capture-before-it-leaves"], p_notes, "used by")
    # journal pages sprinkled
    for i, month in enumerate(months, 1):
        link(f"Journal/{month}-page.md", pp[people[(i - 1) % len(people)][0]], "mentions")
        link(f"Journal/{month}-page.md", p_city if i % 2 else p_quiet, "about")
    # home / values / goals
    for target in [p_city, p_room, p_studio, p_quiet]:
        link("Me/goals.md", target, "guides")
    link("Me/goal-deep-reading.md", ss["the-living-archive"], "guides")
    link("Me/goal-deep-reading.md", pp["ben-okafor"], "guided by")
    link("Me/value-attention.md", p_studio, "guides")
    link("Me/value-craft.md", p_garden, "guides")
    link("Me/value-honesty.md", dd["demo-vault-for-film"], "guides")
    link("Me/aspiration-studio.md", p_city, "inspires")
    link("Me/aspiration-lasting-work.md", p_notes, "inspires")
    link("Me/portrait-patient-builder.md", p_city, "describes")
    for i in range(1, 5):
        link(f"Inbox/capture-{i}.md", p_city, "relates to")

    # deterministic version string
    graph = {
        "schema_version": 1,
        "version": "v1-fictional-demo",
        "today": TODAY,
        "records": records,
        "links": links,
    }
    return {"graph": graph, "docs": docs}


if __name__ == "__main__":
    vault = make_vault()
    graph = vault["graph"]
    types: dict[str, int] = {}
    for record in graph["records"]:
        types[record["type"]] = types.get(record["type"], 0) + 1
    print(f"records: {len(graph['records'])}, links: {len(graph['links'])}")
    print(", ".join(f"{k}:{v}" for k, v in sorted(types.items())))
