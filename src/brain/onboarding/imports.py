"""Import onboarding facts from more sources: a LinkedIn export, the owner's own "about me"
text, or notes already in the vault.

Like the CV step, the client reads the source and proposes records; every record answers an open
onboarding item and quotes an exact excerpt. A LinkedIn export and "about me" text are passed as
text and kept as a source record. Vault notes are read by the engine itself, with the normal
privacy checks, and each record links to the note that holds its excerpt. Settings (dial,
privacy, red lines, delegation, presets, reflection) are never imported: the owner chooses them.
"""

from typing import Any

from brain.kernel.access.visibility import Access
from brain.kernel.errors import BrainError
from brain.kernel.io.lock import vault_lock
from brain.kernel.notes.catalog import Catalog
from brain.kernel.types import Registry
from brain.onboarding import checklist, evidence
from brain.onboarding.cv import FACT_TYPES, NOTE_TAGS
from brain.read import reader
from brain.write import queue
from brain.write.unit import UnitOfWork

PURPOSE = "onboarding import"


class ImportRefused(BrainError, ValueError):
    code = "onboarding-import"
    fix = (
        "Correct the records, notes or excerpts and retry. Ask the owner for anything the "
        "source does not state."
    )


MAX_TEXT, MAX_RECORDS, MAX_NOTES = 100_000, 30, 20
FACTS = frozenset(FACT_TYPES)
PERSONAL = FACTS | {"value", "aspiration", "goal", "preference", "person", "area", "playbook"}
FROM_NOTES = frozenset(
    {"person", "project", "area", "goal", "organization", "source", "skill", "playbook", "note"}
)


def _rules(label: str, types: frozenset[str], profile: set[str], tags: set[str]) -> evidence.Rules:
    return evidence.Rules(
        label=label,
        types=types,
        profile_fields=frozenset(profile),
        profile_message=f"{label} profile fields are limited to: {', '.join(sorted(profile))}.",
        note_tags=frozenset(tags),
        note_message=f"{label} notes may use the tags: {', '.join(sorted(tags))}.",
        scope_message=f"{label} records must answer open onboarding items "
        "(not settings, which the owner chooses).",
        error=ImportRefused,
    )


KINDS: dict[str, evidence.Rules] = {
    "linkedin": _rules("LinkedIn", FACTS, {"name", "location", "languages"}, set(NOTE_TAGS)),
    "about-me": _rules(
        "About me",
        PERSONAL,
        {"name", "preferred_name", "pronouns", "location", "timezone", "languages"},
        {*NOTE_TAGS, "life-context"},
    ),
    "vault-notes": _rules(
        "Vault note",
        FROM_NOTES,
        set(),
        {"background", "work-role", "document", "import-plan", "life-context"},
    ),
}
SOURCE_KIND = {"linkedin": "file", "about-me": "conversation"}
TITLE = {"linkedin": "LinkedIn export", "about-me": "About me"}


def _note_texts(
    unit: UnitOfWork, registry: Registry, notes: list[str], access: Access
) -> dict[str, str]:
    """Readable text of each named note, by path, read exactly as the ``read`` command would."""
    texts = {}
    for ref in notes:
        read = reader.read_note(
            unit.index, registry, ref, depth="full", access=access, purpose=PURPOSE
        )
        if not read.ok or read.withheld or read.text is None or read.path is None:
            raise ImportRefused(f"Cannot import from {ref}: the note is missing or not readable.")
        texts[read.path] = read.text
    return texts


def _facts(
    kind: str,
    *,
    source_name: str,
    source_text: str | None,
    texts: dict[str, str],
    records: list[dict[str, Any]],
    excerpts: list[str],
    known_sources: set[str],
) -> list[evidence.Fact]:
    if kind != "vault-notes":
        assert source_text is not None
        if any(not excerpt.strip() or excerpt not in source_text for excerpt in excerpts):
            raise ImportRefused(
                "Every record needs an exact supporting excerpt from the source text."
            )
        title = f"{TITLE[kind]}: {source_name}"
        source = {
            "type": "source",
            "title": title,
            "kind": SOURCE_KIND[kind],
            "sections": {"Summary": f"{TITLE[kind]} supplied for onboarding."},
        }
        pairs = zip(records, excerpts, strict=True)
        # A later batch from the same source links to the source record the first one made.
        first = [] if title in known_sources else [evidence.Fact(source)]
        return [*first, *(evidence.Fact(c, e, title) for c, e in pairs)]
    facts = []
    for content, excerpt in zip(records, excerpts, strict=True):
        found = next((path for path, text in texts.items() if excerpt.strip() in text), None)
        if not excerpt.strip() or found is None:
            raise ImportRefused("Every record needs an exact supporting excerpt from a named note.")
        facts.append(evidence.Fact(content, excerpt, found.removesuffix(".md")))
    return facts


def _validate(
    kind: str, source_name: str, source_text: str | None, notes: list[str], counts: tuple[int, int]
) -> None:
    if kind not in KINDS or not source_name.strip():
        raise ImportRefused("Choose linkedin, about-me or vault-notes and name the source.")
    records, excerpts = counts
    if not records or records > MAX_RECORDS or records != excerpts:
        raise ImportRefused(f"Use 1 to {MAX_RECORDS} records, one exact excerpt each.")
    if kind == "vault-notes":
        if source_text or not notes or len(notes) > MAX_NOTES:
            raise ImportRefused(f"Name 1 to {MAX_NOTES} vault notes and no source text.")
    elif notes or not source_text or not source_text.strip() or len(source_text) > MAX_TEXT:
        raise ImportRefused(f"Pass the readable source text (at most {MAX_TEXT} characters).")


def run(  # noqa: PLR0913
    unit: UnitOfWork,
    registry: Registry,
    *,
    by: str,
    kind: str,
    source_name: str,
    source_text: str | None,
    notes: list[str],
    records: list[dict[str, Any]],
    excerpts: list[str],
    access: Access,
) -> dict[str, Any]:
    """Check the whole import, then submit it as one change or one proposal.

    A batch from a source whose earlier batch still awaits review is refused, so the two never
    write the same source record.
    """
    _validate(kind, source_name, source_text, notes, (len(records), len(excerpts)))
    root = unit.root
    name = source_name.strip()
    with vault_lock(root, by=by):
        for waiting in queue.list_proposals(root, queue.ProposalStatus.PENDING):
            if waiting.details.get("import_source") == [kind, name]:
                raise ImportRefused(
                    f"An earlier batch from {name} awaits review ({waiting.id}). Ask the owner "
                    "to decide it in chat first."
                )
        texts = _note_texts(unit, registry, notes, access) if kind == "vault-notes" else {}
        known = {entry.title for entry in Catalog.scan(root).notes() if entry.type == "source"}
        facts = _facts(
            kind,
            source_name=source_name.strip(),
            source_text=source_text,
            texts=texts,
            records=records,
            excerpts=excerpts,
            known_sources=known,
        )
        open_items = checklist.open_items(checklist.progress(unit.index, registry))
        files, quoted = evidence.prepare(
            unit, registry, by=by, rules=KINDS[kind], facts=facts, open_items=open_items
        )
        submitted = unit.submit(
            registry.types[str(facts[0].content["type"])],
            registry=registry,
            op="capture",
            by=by,
            files=files,
            note_id=None,
            details={
                "onboarding_import": kind,
                "import_source": [kind, name],
                "import_evidence": quoted,
            },
            summary=f"Prefill onboarding from {KINDS[kind].label.lower()} ({source_name.strip()})",
        )
    if submitted.proposal:
        proposal = submitted.proposal
        return {"proposal_id": proposal.id, "review": proposal.review, "applied": False}
    assert submitted.change is not None
    return {"applied": True, "change_id": submitted.change.id, "imported": list(quoted)}
