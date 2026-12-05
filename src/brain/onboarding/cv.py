"""CV-first onboarding: the client extracts facts; the engine validates and queues them."""

import json
from pathlib import Path
from typing import Any

from brain.core import fileio
from brain.core.catalog import Catalog, Entry
from brain.core.lock import vault_lock
from brain.core.record import from_input
from brain.core.types import Registry
from brain.history.changelog import FileChange, apply_changes
from brain.write import create, queue
from brain.write.gateway import assess, submit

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
    from brain.onboarding.gate import decisions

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


def intake(
    root: Path,
    registry: Registry,
    *,
    by: str,
    decision: str,
    source_name: str | None,
    source_text: str | None,
    records: list[dict[str, Any]],
    excerpts: list[str],
) -> dict[str, Any]:
    from brain.onboarding import recipe

    with vault_lock(root, by=by):
        current = status(root)
        if current.get("proposal_id"):
            pending = queue.get(root, current["proposal_id"])
            assert pending is not None
            if pending.by != by and by != queue.OWNER:
                raise ValueError(
                    "CV extraction awaits local chat review; resume with its original client."
                )
            return {"proposal_id": pending.id, "review": pending.review, "already_pending": True}
        if current["resolved"]:
            return {"cv": current, "already_resolved": True}
        previous = fileio.read_text(root, STATE)
        if decision == "declined":
            if source_name or source_text or records or excerpts:
                raise ValueError("Declining the CV must not include document content or records.")
            change = apply_changes(
                root,
                op="onboarding_cv",
                by=by,
                files=[FileChange(STATE, previous, '{"decision":"declined"}\n')],
            )
            return {"cv": {"decision": "declined", "resolved": True}, "change_id": change.id}
        if (
            decision != "provided"
            or not source_name
            or not source_name.strip()
            or not source_text
            or not source_text.strip()
        ):
            raise ValueError("A provided CV needs its name and readable source text.")
        if len(source_text) > 100_000 or len(records) > 30 or len(records) != len(excerpts):
            raise ValueError(
                "Use up to 30 records, one exact excerpt each, and at most 100000 CV characters."
            )
        if any(not excerpt.strip() or excerpt not in source_text for excerpt in excerpts):
            raise ValueError(
                "Every record needs an exact supporting excerpt from the supplied CV text."
            )
        pending_items = recipe.progress(root, registry)["pending"]
        catalog = Catalog.scan(root)
        source_title = "CV: " + source_name.strip()
        supplied = [
            {
                "type": "source",
                "title": source_title,
                "kind": "file",
                "sections": {
                    "Summary": "CV supplied for onboarding; facts retain their source evidence."
                },
            },
            *records,
        ]
        files = []
        evidence: dict[str, str] = {}
        for index, content in enumerate(supplied):
            record = from_input(content)
            if index:
                if record.type_name not in FACT_TYPES or not any(
                    record.type_name == item["template"]
                    and recipe._matches(record.fields, item["rule"], item["expected"])
                    for item in pending_items
                ):
                    raise ValueError("CV records must answer unfinished factual onboarding items.")
                if record.type_name == "profile" and record.fields.keys() - {
                    "type",
                    "title",
                    "name",
                    "location",
                    "languages",
                    "tags",
                    "sensitivity",
                }:
                    raise ValueError(
                        "CV profile fields are limited to factual name, location and languages."
                    )
                if (
                    record.type_name == "note"
                    and not set(record.fields.get("tags", [])) <= NOTE_TAGS
                ):
                    raise ValueError(
                        "CV notes may describe background, work, constraints and documents."
                    )
                content = dict(content)
                content["body"] = (
                    str(content.get("body", ""))
                    + f"\n\nCV source: [[{source_title}]]\n\nCV evidence: "
                    + excerpts[index - 1]
                )
            dry = create.create_note(
                root, registry, content, source=by, dry_run=True, catalog=catalog
            )
            if not dry.ok or not dry.path or not dry.text:
                raise ValueError(
                    "Invalid CV record: " + "; ".join(issue.message for issue in dry.issues)
                )
            item = FileChange(dry.path, None, dry.text)
            assess(root, op="capture", by=by, files=[item], details={}, registry=registry)
            files.append(item)
            catalog = Catalog(
                [
                    *catalog.entries.values(),
                    Entry(dry.path, True, dry.id, str(content["title"]), str(content["type"])),
                ],
                catalog.problems,
            )
            if index:
                evidence[dry.path] = excerpts[index - 1]
        state = {
            "decision": "provided",
            "source_name": source_name.strip(),
            "records": [item.path for item in files],
        }
        files.append(FileChange(STATE, previous, json.dumps(state) + "\n"))
        submitted = submit(
            root,
            registry.types["source"],
            registry=registry,
            op="capture",
            by=by,
            files=files,
            note_id=None,
            details={"cv_intake": True, "cv_evidence": evidence},
            summary="Prefill onboarding from the supplied CV",
        )
        if submitted.proposal:
            return {
                "proposal_id": submitted.proposal.id,
                "review": submitted.proposal.review,
                "applied": False,
            }
        assert submitted.change is not None
        return {
            "cv": status(root),
            "applied": True,
            "change_id": submitted.change.id,
            "imported": [item.path for item in files if item.path.endswith(".md")],
        }
