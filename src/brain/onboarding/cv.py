"""CV-first onboarding state: whether the CV step is answered, declined or awaiting review.

The import itself lives in ``brain.onboarding.cv_intake``.
"""

import json
from pathlib import Path
from typing import Any

from brain.kernel.io import fileio
from brain.onboarding.choices import decisions
from brain.write import queue

STATE = "_brain/onboarding/cv.json"
ITEM = "cv:intake"
QUESTION = (
    "Please attach your CV or paste its text so I can prefill your onboarding answers. "
    "If you do not have one or prefer not to share it, say skip."
)
FACT_TYPES = {
    "profile",
    "organization",
    "skill",
    "competence",
    "project",
    "claim",
    "note",
    "source",
    "document",
}
NOTE_TAGS = {"background", "work-role", "constraints", "document", "import-plan"}


def status(root: Path) -> dict[str, Any]:
    selected = decisions(root)
    raw = fileio.read_text(root, STATE)
    state = json.loads(raw) if raw else {}
    if not isinstance(state, dict) or state.get("decision") not in {None, "provided", "declined"}:
        raise ValueError("Invalid CV intake state.")
    if state:
        return {**state, "resolved": True}
    if selected.get(ITEM) in {"declined", "not-applicable"}:
        return {"decision": "declined", "resolved": True}
    if selected.get("finished") == "confirmed":
        return {"decision": "legacy-completed", "resolved": True}
    for proposal in queue.list_proposals(root):
        if proposal.details.get("cv_intake"):
            return {"decision": "awaiting-review", "resolved": False, "proposal_id": proposal.id}
    return {"decision": "requested", "resolved": False, "question": QUESTION}


def guidance(root: Path) -> dict[str, Any]:
    return {
        **status(root),
        "command": "onboarding_cv",
        "instructions": "Ask for the CV first. Read the supplied document "
        "using client tools, then use types/template and propose only explicitly supported facts. "
        "Import explicitly supported facts under the shared autonomy policy. "
        "Report what was saved; ask only unanswered questions one at a time. "
        "Do not infer values, aspirations, goals, preferred name, timezone, dial, privacy, "
        "constitution, delegation or reflection choices from a CV. Confirm dated information "
        "before treating it as current. If unreadable, request readable text; never invent facts.",
    }
