"""Import a CV: validate the client's extracted facts and save or queue them under policy."""

import json
from typing import Any

from brain.history.changelog import FileChange, apply_changes
from brain.kernel.errors import BrainError
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.kernel.types import Registry
from brain.onboarding import checklist, evidence
from brain.onboarding.cv import FACT_TYPES, NOTE_TAGS, STATE, status
from brain.write import queue
from brain.write.unit import UnitOfWork


class CvRefused(BrainError, ValueError):
    """A CV import the engine refuses, with a reason the AI client can act on."""

    code = "onboarding-cv"
    fix = (
        "Correct the records or excerpts and retry. Ask the owner for anything the CV does "
        "not state."
    )


RULES = evidence.Rules(
    label="CV",
    types=frozenset(FACT_TYPES),
    profile_fields=frozenset({"name", "location", "languages"}),
    profile_message="CV profile fields are limited to factual name, location and languages.",
    note_tags=frozenset(NOTE_TAGS),
    note_message="CV notes may describe background, work, constraints and documents.",
    scope_message="CV records must answer unfinished factual onboarding items.",
    error=CvRefused,
)


def intake(  # noqa: PLR0913
    unit: UnitOfWork,
    registry: Registry,
    *,
    by: str,
    decision: str,
    source_name: str | None,
    source_text: str | None,
    records: list[dict[str, Any]],
    excerpts: list[str],
) -> dict[str, Any]:
    root = unit.root
    with vault_lock(root, by=by):
        current = status(root)
        if current.get("proposal_id"):
            pending = queue.get(root, current["proposal_id"])
            assert pending is not None
            if pending.by != by and by != queue.OWNER:
                raise CvRefused(
                    "CV extraction awaits local chat review; resume with its original client."
                )
            return {"proposal_id": pending.id, "review": pending.review, "already_pending": True}
        if current["resolved"]:
            return {"cv": current, "already_resolved": True}
        previous = fileio.read_text(root, STATE)
        if decision == "declined":
            if source_name or source_text or records or excerpts:
                raise CvRefused("Declining the CV must not include document content or records.")
            change = apply_changes(
                root,
                op="onboarding_cv",
                by=by,
                files=[FileChange(STATE, previous, '{"decision":"declined"}\n')],
                consent=unit.context.consent,
            )
            return {"cv": {"decision": "declined", "resolved": True}, "change_id": change.id}
        if (
            decision != "provided"
            or not source_name
            or not source_name.strip()
            or not source_text
            or not source_text.strip()
        ):
            raise CvRefused("A provided CV needs its name and readable source text.")
        if len(source_text) > 100_000 or len(records) > 30 or len(records) != len(excerpts):
            raise CvRefused(
                "Use up to 30 records, one exact excerpt each, and at most 100000 CV characters."
            )
        if any(not excerpt.strip() or excerpt not in source_text for excerpt in excerpts):
            raise CvRefused(
                "Every record needs an exact supporting excerpt from the supplied CV text."
            )
        open_items = checklist.open_items(checklist.progress(unit.index, registry))
        source_title = "CV: " + source_name.strip()
        source = {
            "type": "source",
            "title": source_title,
            "kind": "file",
            "sections": {
                "Summary": "CV supplied for onboarding; facts retain their source evidence."
            },
        }
        facts = [
            evidence.Fact(source),
            *(
                evidence.Fact(content, excerpt, source_title)
                for content, excerpt in zip(records, excerpts, strict=True)
            ),
        ]
        files, quoted = evidence.prepare(
            unit, registry, by=by, rules=RULES, facts=facts, open_items=open_items
        )
        state = {
            "decision": "provided",
            "source_name": source_name.strip(),
            "records": [item.path for item in files],
        }
        files.append(FileChange(STATE, previous, json.dumps(state) + "\n"))
        submitted = unit.submit(
            registry.types["source"],
            registry=registry,
            op="capture",
            by=by,
            files=files,
            note_id=None,
            details={"cv_intake": True, "cv_evidence": quoted},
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
