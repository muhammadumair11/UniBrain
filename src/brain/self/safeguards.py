"""Evidence checks and opt-in settings for self-understanding."""

import datetime as dt
from pathlib import Path
from typing import Any

from brain.agency.policy import PolicyError, related, settings
from brain.core import fileio
from brain.core.catalog import Catalog
from brain.core.links import property_links
from brain.core.note import Note
from brain.core.types import Layer
from brain.core.validate import date_value
from brain.meaning.embed import HashingEmbedder, choose
from brain.meaning.store import rank
from brain.read.purpose import denied

FEATURES = (
    "meta",
    "arisings",
    "patterns",
    "discrepancy",
    "self_lens",
    "polarities",
    "sheaths",
    "mirror",
    "safeguards",
)
LIMITATION = (
    "This summary reflects records you chose to keep. "
    "It cannot tell who you are or explain why something happened."
)
MIRROR_RULES = (
    "Reflect using the owner's words.",
    "Cite the note behind a reflection.",
    "Ask an open question.",
    "Keep advice out of the reflection.",
)
DIAGNOSES = (
    "disorder",
    "adhd",
    "depress",
    "narciss",
    "bipolar",
    "autis",
    "ocd",
    "psychopath",
    "sociopath",
    "borderline",
    "trauma response",
    "mentally ill",
)


def portrait_language_issue(statement: str) -> str | None:
    """Classify disallowed portrait wording across entry points."""
    lowered = " ".join(statement.casefold().replace("\u2019", "'").split())
    if lowered.startswith(("you are ", "you're ", "he is ", "she is ", "they are ")):
        return "portrait-language"
    if any(word in lowered for word in DIAGNOSES):
        return "portrait-diagnosis"
    return None


def enabled(root: Path, feature: str) -> bool:
    return settings(root, "self").get(feature, False) is True


def _statement(fields: dict[str, Any]) -> str:
    return " ".join(str(fields.get("statement", "")).casefold().split())


def _portrait_subject(statement: str) -> str:
    for prefix in ("you act as someone who ", "you tend to ", "you often ", "you usually ", "you "):
        if statement.startswith(prefix):
            return statement.removeprefix(prefix)
    return statement


def _portrait_veto_review(
    root: Path, catalog: Catalog, path: str, statement: str, evidence: set[str]
) -> bool:
    """Block exact repeats and flag possible paraphrases for the owner."""
    vetoes: list[str] = []
    for entry in catalog.notes():
        if entry.type != "portrait" or entry.path == path:
            continue
        note = Note.parse(fileio.read_text(root, entry.path) or "")
        if note.frontmatter_error is not None:
            continue
        old = note.fields()
        previous = _statement(old)
        if previous == statement and (
            old.get("vetoed")
            or (
                old.get("status") == "contested"
                and not (evidence - related(catalog, old, entry.path, "evidence"))
            )
        ):
            raise PolicyError("The owner already contested or vetoed this portrait.")
        if (
            previous
            and old.get("vetoed")
            and not old.get("encrypted")
            and old.get("sensitivity") not in ("confidential", "secret")
            and not denied(old.get("use_limits"), None)
        ):
            vetoes.append(_portrait_subject(previous))
    if not vetoes:
        return False
    embedder = choose(root)
    query, *vectors = embedder.embed([_portrait_subject(statement), *vetoes])
    threshold = 0.48 if isinstance(embedder, HashingEmbedder) else 0.72
    return bool(
        rank(
            {str(i): [vector] for i, vector in enumerate(vectors)},
            [query],
            limit=1,
            min_score=threshold,
        )
    )


def _targets(catalog: Catalog, fields: dict[str, Any], path: str) -> set[str]:
    return {
        entry.path
        for link in property_links(fields)
        if (resolved := catalog.resolve(link, path).path)
        and (entry := catalog.get(resolved))
        and entry.type == "arising"
    }


def validate_change(
    root: Path,
    catalog: Catalog,
    path: str,
    before: dict[str, Any],
    after: dict[str, Any],
    *,
    layer: Layer,
    ai: bool,
    on: dt.date,
    review_reasons: set[str] | None = None,
) -> bool:
    if not after:
        return False
    kind = after.get("type")
    statement_changed = before.get("statement") != after.get("statement")
    if (
        kind == "pattern"
        and ai
        and any(before.get(key) != after.get(key) for key in ("named_by_owner", "vetoed"))
        and (before or after.get("named_by_owner") or after.get("vetoed"))
    ):
        raise PolicyError("Naming or vetoing a pattern requires the owner.")
    if kind == "pattern" and not before and after.get("status") != "hypothesis":
        raise PolicyError("A new pattern begins as a hypothesis.")
    if kind == "portrait":
        if statement_changed and portrait_language_issue(_statement(after)):
            raise PolicyError("Describe dated behaviour without identity labels or diagnoses.")
        if ai:
            if before.get("owner_reply", "") != after.get("owner_reply", "") or (
                bool(before.get("vetoed")) != bool(after.get("vetoed"))
            ):
                raise PolicyError("Only the owner can reply to or veto a portrait.")
            if after.get("status") == "standing" and before.get("status") != "standing":
                raise PolicyError("Only the owner can accept a portrait.")
            if before.get("vetoed") and (
                statement_changed or before.get("evidence") != after.get("evidence")
            ):
                raise PolicyError("The owner vetoed this portrait.")
    # Statements about the owner: patterns, portraits and inferred records.
    portrait_like = kind in {"pattern", "portrait"}
    inferred = portrait_like or (
        kind in {"preference", "skill", "competence"} and after.get("inferred") is True
    )
    changed = not before or any(
        before.get(key) != after.get(key)
        for key in (
            "statement",
            "evidence",
            "against",
            "evidence_reason",
            "expires",
            "review_by",
            "inferred",
            "level",
            "confidence",
            "status",
        )
    )
    if (
        inferred
        and changed
        and not (after.get("vetoed") or after.get("status") in {"dissolved", "retired"})
    ):
        expires = date_value(after.get("review_by" if kind == "portrait" else "expires"))
        if expires is None or expires < on:
            raise PolicyError("An inference about the owner needs a current expiry date.")
        links = property_links({"evidence": after.get("evidence")})
        targets = related(catalog, after, path, "evidence")
        if len(targets) < (3 if portrait_like else 1) or len(targets) != len(links):
            raise PolicyError("Cite distinct, resolvable owner records as evidence.")
        days: set[dt.date] = set()
        for target in targets:
            raw = fileio.read_text(root, target)
            note = Note.parse(raw or "")
            if (day := date_value(note.get("date") or note.get("created"))) is not None:
                days.add(day)
            if (
                catalog.get(target) is None
                or note.frontmatter_error is not None
                or note.get("source") != "owner"
                or note.get("type") == "secret"
                or (
                    ai
                    and (
                        note.get("sensitivity") in ("confidential", "secret")
                        or denied(note.get("use_limits"), None)
                    )
                )
            ):
                raise PolicyError("Evidence must come from readable owner records.")
        if kind == "portrait" and (not days or (max(days) - min(days)).days < 7):
            raise PolicyError("A portrait needs evidence from more than one week.")
        if kind == "portrait" and ai:
            if (
                before.get("status") == "contested"
                and statement_changed
                and not (targets - related(catalog, before, path, "evidence"))
            ):
                raise PolicyError("A contested portrait needs new evidence before revision.")
            changed_claim = not before or any(
                before.get(key) != after.get(key)
                for key in ("statement", "evidence", "against", "evidence_reason")
            )
            if changed_claim:
                reason = after.get("evidence_reason")
                if not isinstance(reason, str) or not reason.strip():
                    raise PolicyError("Explain how the cited records support the portrait.")
                against = related(catalog, after, path, "against")
                against_links = property_links({"against": after.get("against")})
                if against & targets or len(against) != len(against_links):
                    raise PolicyError(
                        "Counter-evidence needs distinct links outside the supporting evidence."
                    )
                for target in against:
                    text = fileio.read_text(root, target)
                    note = Note.parse(text or "")
                    if (
                        text is None
                        or note.frontmatter_error is not None
                        or note.get("type") == "secret"
                        or note.get("encrypted")
                        or note.get("sensitivity") in ("confidential", "secret")
                        or denied(note.get("use_limits"), None)
                    ):
                        raise PolicyError("Counter-evidence must come from readable records.")
                if after.get("status") == "standing":
                    raise PolicyError(
                        "Propose a new portrait when changing a standing claim or its evidence."
                    )
            if (not before or statement_changed) and _portrait_veto_review(
                root, catalog, path, _statement(after), targets
            ):
                if review_reasons is not None:
                    review_reasons.add("Possible restatement of a vetoed portrait.")
                return True
        if kind == "pattern" and ai:
            for entry in catalog.notes():
                if entry.type != "pattern":
                    continue
                raw = fileio.read_text(root, entry.path)
                old_note = Note.parse(raw or "")
                if (
                    old_note.frontmatter_error is None
                    and old_note.get("vetoed") is True
                    and (_statement(old_note.fields()) == _statement(after))
                ):
                    raise PolicyError(
                        "The owner vetoed this pattern. A new proposal needs a revised statement."
                    )
    return (
        ai
        and layer is Layer.MODEL
        and bool(_targets(catalog, after, path) - _targets(catalog, before, path))
    )
