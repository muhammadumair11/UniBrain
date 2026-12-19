"""Context bundle types, budgets and goal-evidence thresholds."""

from __future__ import annotations

from dataclasses import dataclass, field

from brain.kernel.validation import Issue, Severity

CHARS_PER_TOKEN = 4  # a rough, model-independent estimate; budgets are guidance, not limits
ITEM_OVERHEAD = 40  # tokens for an item's title, path and reason
MORE_LIMIT = 20
GOAL_SEED_MIN_SIMILARITY = 0.5
GOAL_SEED_RELATIVE_SIMILARITY = 0.75
GOAL_HOP_MIN_SIMILARITY = 0.65


@dataclass(frozen=True)
class Step:
    """One link on the path from a seed: from `source` along `relation` to `target`."""

    source: str
    relation: str
    direction: str  # "forward" (the source links to the target) or "backward"
    target: str
    similarity: float | None = None  # cosine for an inferred meaning link
    source_path: str | None = None  # exact citation when titles are shared
    target_path: str | None = None


@dataclass
class ContextItem:
    path: str
    id: str | None
    title: str
    type: str | None
    score: float
    seed: str | None  # why it is a starting note: "named" or "keywords: …"; None if reached
    why: list[Step] = field(default_factory=list)
    excerpt: str | None = None
    withheld: str | None = None
    tokens: int = 0
    goal_evidence: GoalEvidence | None = None


@dataclass
class GoalEvidence:
    """The independent route from the goal side, if reached."""

    from_current: bool
    from_goal: bool
    seed: str | None
    why: list[Step]


@dataclass
class GoalContext:
    """The owner-supplied conditions for a goal-directed context bundle."""

    current_state: str
    goal: str
    constraints: str
    shared_evidence: bool = False


@dataclass
class ContextBundle:
    ok: bool
    purpose: str = ""
    query: str = ""
    rulebook: str = ""  # "0.5 (literature)"
    items: list[ContextItem] = field(default_factory=list)
    more: list[dict[str, str]] = field(default_factory=list)
    excluded_by_use_limits: int = 0
    considered: int = 0
    budget: int = 0
    used: int = 0
    issues: list[Issue] = field(default_factory=list)
    meaning_backend: str | None = None
    goal_context: GoalContext | None = None


def _issue(code: str, message: str, fix: str, severity: Severity = Severity.ERROR) -> Issue:
    return Issue(severity, code, None, message, fix)


# ------------------------------------------------------------------------------- use limits
