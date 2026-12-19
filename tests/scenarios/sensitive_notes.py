"""Confidential notes: an AI may write one, then sees only its title; search hides the text."""

import json

from _check import check, finish
from _onboarded import ROOT, cli

from brain.agency.permissions import digest
from brain.write import queue

note = {
    "type": "note",
    "title": "Health 2026-12-11",
    "tags": ["health"],
    "sensitivity": "confidential",
    "body": "Headache after lunch.",
}
written = cli("write", json.dumps(note))
data = written.get("data") or {}
check(
    "health entry waits for review",
    written["ok"]
    and data.get("proposal_id")
    and not data.get("written")
    and not (ROOT / data["path"]).exists(),
)
proposal = queue.get(ROOT, data["proposal_id"])
assert proposal
approved = cli(
    "--session",
    data["resume_session"],
    "review",
    "confirm",
    proposal.id,
    digest(proposal.files),
    "yes",
)
check("confirmed health entry is committed", approved["ok"] and approved.get("change_id"))
read = cli("read", "Health 2026-12-11", "--depth", "full")
shown = read.get("data") or {}
check(
    "reading it back is withheld",
    read["ok"] and shown.get("withheld") and not shown.get("text"),
    shown.get("withheld"),
)
check(
    "search does not show its text",
    "Headache after lunch" not in json.dumps(cli("find", "headache")),
)
finish()
