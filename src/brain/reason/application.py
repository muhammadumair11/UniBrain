"""Evidence-backed application fit, using a fixed rubric."""

from typing import Any

from brain.index.store import Index
from brain.kernel.access.visibility import Access
from brain.kernel.types import Registry
from brain.read.reader import ReadResult, read_note

DIMENSIONS = (
    "requirements",
    "evidence",
    "motivation",
    "mission",
    "references",
    "timeline",
)
LEVELS = {"blocked": 1, "weak": 2, "mixed": 3, "supported": 4, "strong": 5}


def assess(
    index: Index,
    registry: Registry,
    judgments: list[dict[str, Any]],
    *,
    access: Access,
    purpose: str,
) -> dict[str, Any]:
    """Resolve citations; rate only dimensions backed by a readable record."""
    if not purpose.strip():
        raise ValueError("Provide a purpose for evidence access.")
    by_dimension: dict[str, tuple[str, list[str]]] = {}
    for item in judgments:
        dimension = item.get("dimension")
        level = item.get("level")
        refs = item.get("refs", [])
        if (
            not isinstance(dimension, str)
            or dimension not in DIMENSIONS
            or dimension in by_dimension
            or not isinstance(level, str)
            or level not in (*LEVELS, "unknown")
            or not isinstance(refs, list)
            or len(refs) > 5
            or any(not isinstance(ref, str) or not ref.strip() for ref in refs)
        ):
            raise ValueError(
                "Provide unique rubric dimensions, anchored levels and up to five refs."
            )
        by_dimension[dimension] = (level, refs)

    looked_up: dict[str, ReadResult] = {}
    rows = []
    scores: list[int] = []
    for dimension in DIMENSIONS:
        level, refs = by_dimension.get(dimension, ("unknown", []))
        citations = {}
        for ref in sorted(set(refs)):
            if ref not in looked_up:
                looked_up[ref] = read_note(index, registry, ref, access=access, purpose=purpose)
            note = looked_up[ref]
            if note.ok and not note.withheld and note.path:
                citations[note.path] = note.title
        ready = bool(refs) and all(
            looked_up[ref].ok and not looked_up[ref].withheld and looked_up[ref].path
            for ref in refs
        )
        score = LEVELS.get(level) if ready else None
        if score is not None:
            scores.append(score)
        rows.append(
            {
                "dimension": dimension,
                "level": level if ready else "unknown",
                "score": score,
                "citations": [
                    {"path": path, "title": title} for path, title in sorted(citations.items())
                ],
            }
        )
    return {
        "rows": rows,
        "rated": len(scores),
        "score": round(sum(scores) / len(DIMENSIONS), 2)
        if len(scores) == len(DIMENSIONS)
        else None,
    }
