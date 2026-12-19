"""Every record the shipped skills tell the AI to save is accepted by its type, and the status
changes they use are allowed (checked with dry runs, then on real records)."""

from _check import check, finish
from _onboarded import OWNER

from brain.app.bus import dispatch

samples = {
    "end-of-day": [
        {
            "type": "action",
            "title": "Sent the draft",
            "did": "Sent the grant draft to Sara",
            "date": "2026-12-11",
        },
        {"type": "task", "title": "Call the bank", "due": "2026-12-12", "status": "todo"},
        {"type": "journal", "title": "Day wrap 2026-12-11", "date": "2026-12-11"},
    ],
    "inbox": [
        {"type": "task", "title": "Renew gym", "due": "2026-12-20"},
        {"type": "idea", "title": "Alerts beat dashboards", "statement": "Alerts beat dashboards."},
        {"type": "note", "title": "Kafka brokers", "tags": ["kafka"]},
    ],
    "course": [
        {
            "type": "project",
            "title": "ML course",
            "status": "active",
            "outcome": "Finish all modules",
            "deadline": "2027-03-01",
        },
        {"type": "note", "title": "Lesson 4", "tags": ["course"]},
        {"type": "task", "title": "Exercise 2.1", "due": "2026-12-15"},
    ],
    "meeting-notes": [
        {"type": "decision", "title": "Move launch to May"},
        {"type": "task", "title": "Send budget", "due": "2026-12-18"},
        {
            "type": "conversation",
            "title": "Board meeting",
            "date": "2026-12-11",
            "medium": "in person",
        },
    ],
    "retrospective": [
        {
            "type": "playbook",
            "title": "Launch checklist",
            "when": "Before any launch",
            "steps": ["Freeze scope a week before"],
        },
        {
            "type": "preference",
            "title": "Short meetings",
            "domain": "work",
            "statement": "Keep meetings under 30 minutes.",
        },
        {"type": "task", "title": "Write launch checklist", "due": "2027-01-10"},
    ],
    "job-search": [
        {
            "type": "opportunity",
            "title": "Data engineer at Acme",
            "kind": "job",
            "provider": "Acme",
            "posting_url": "https://example.org/jobs/1",
            "status": "found",
            "next_action": "Tailor CV",
            "next_action_due": "2026-12-20",
        }
    ],
    "follow-ups": [{"type": "task", "title": "Send Ali the paper", "due": "2026-12-14"}],
    "dates": [
        {"type": "event", "title": "Sara's birthday", "date": "2027-05-03", "tags": ["birthday"]}
    ],
    "documents": [
        {"type": "note", "title": "Passport", "tags": ["document"], "sensitivity": "personal"},
        {"type": "task", "title": "Renew passport", "due": "2027-02-01"},
    ],
    "travel": [
        {
            "type": "project",
            "title": "Istanbul trip",
            "status": "planning",
            "deadline": "2027-04-10",
        },
        {
            "type": "event",
            "title": "Flight to Istanbul",
            "date": "2027-04-10",
            "place": "LHE airport",
        },
        {"type": "task", "title": "Pack adapter", "due": "2027-04-09"},
    ],
    "health-log": [
        {
            "type": "note",
            "title": "Health 2026-12-11",
            "tags": ["health"],
            "sensitivity": "confidential",
        }
    ],
    "habits": [
        {
            "type": "playbook",
            "title": "Morning stretch",
            "tags": ["habit"],
            "when": "Every morning",
            "steps": ["Stretch for ten minutes"],
        }
    ],
    "values-check": [
        {"type": "note", "title": "Offer vs values"},
        {"type": "decision", "title": "Take the offer"},
    ],
    "gratitude": [
        {
            "type": "journal",
            "title": "Gratitude 2026-12-11",
            "tags": ["gratitude"],
            "date": "2026-12-11",
        }
    ],
    "monthly-review": [
        {"type": "intent", "title": "Read more", "statement": "Read 20 minutes a day next month."}
    ],
    "quarterly-review": [
        {"type": "goal", "title": "Ship v2", "horizon": "3m", "measure": "v2 released"}
    ],
    "paper": [
        {"type": "source", "title": "Smith 2024", "kind": "paper"},
        {
            "type": "claim",
            "title": "Sleep improves recall",
            "statement": "Sleep improves recall.",
            "epistemic_status": "hypothesis",
        },
    ],
    "research": [
        {"type": "note", "title": "Remote work synthesis"},
        {"type": "idea", "title": "Hybrid beats remote", "statement": "Hybrid beats fully remote."},
    ],
    "import": [
        {"type": "person", "title": "Omar", "relationship": "colleague"},
        {"type": "source", "title": "Notion export", "kind": "file"},
    ],
}

for skill, contents in samples.items():
    for content in contents:
        result = dispatch(OWNER, "write", {"content": content, "dry_run": True})
        errors = "; ".join(e["message"] for e in result.get("errors", []))
        check(f"{skill}: a {content['type']} is accepted", result["ok"], errors)


def write(content: dict) -> str:
    result = dispatch(OWNER, "write", {"content": content})
    assert result["ok"], result["errors"]
    return result["data"]["path"]


task = write({"type": "task", "title": "Call the bank", "due": "2026-12-12"})
capture = write({"type": "capture", "title": "Buy stamps"})
role = write(
    {
        "type": "opportunity",
        "title": "Data engineer at Acme",
        "kind": "job",
        "provider": "Acme",
        "posting_url": "https://example.org/j",
    }
)
changes = (
    (task, "status", "done"),
    (capture, "processed_into", ["[[Call the bank]]"]),
    (capture, "status", "processed"),
    (role, "status", "shortlisted"),
)
for ref, name, value in changes:
    result = dispatch(OWNER, "update_field", {"ref": ref, "name": name, "value": value})
    check(f"{ref.rsplit('/', 1)[-1]}: {name} -> {value}", result["ok"], result.get("errors"))
new = dispatch(OWNER, "find", {"types": ["capture"], "status": "new"})
check("find filters captures by status", new["ok"])
finish()
