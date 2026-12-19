"""Read-only first-choice recommendations for the conversational router."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ruamel.yaml.error import YAMLError

from brain.kernel.blocks.yaml_text import read_yaml
from brain.skills import manifest
from brain.skills.registry import NAME, ROUTER, TEMPLATE_SKILLS, skill_folders, skills_root

_QUOTED = re.compile(
    r"(?m:^ {0,3}>[^\n]*)|```[\s\S]*?(?:```|\Z)|`[^`\n]+`|"
    r'"[^"\n]+"|\u201c[^\u201d\n]+\u201d|'
    r"(?<!\w)'[^'\n]+'(?!\w)|\u2018[^\u2019\n]+\u2019"
)
_CHAIN = re.compile(
    r"(?:[,.;]\s*|\s+)(?:and\s+)?then\s+(?!(?:i|we|he|she|they|it)\b)|"
    r"(?:,\s*|\s+)and\s+(?=(?:remind me|look up|brainstorm|draft an?|run)\b)",
    re.IGNORECASE,
)
_EXPLICIT = re.compile(
    r"^(?:please\s+)?(?:use|run)\s+(?!the\b|an?\b|my\b|our\b|this\b|that\b)`?([a-z0-9-]+)\b"
)
_INVOCATION = re.compile(r"^--(?:unibrain|brain)(?=\s|$)\s*", re.IGNORECASE)
_DIRECT_SKILL = re.compile(r"^([a-z0-9-]+)(?=\s|$)", re.IGNORECASE)
_UNSURE = re.compile(r"\b(?:or maybe|either .* or|not sure whether)\b")
_NEGATED = re.compile(r"^\s*(?:please\s+)?(?:do not|don['\u2019]t|never)\b", re.I)
_CAPTURE_WRAPPER = re.compile(
    r"^(?:please\s+)?(?:remember|save|write down|jot down|keep a note)\b", re.I
)
_SPECIALIZED_CAPTURE = {"article", "aspire", "book", "conversation", "people", "video"}


@dataclass(frozen=True)
class Step:
    skill: str
    request: str
    announcement: str


@dataclass(frozen=True)
class Route:
    steps: tuple[Step, ...] = ()
    suggestion: str | None = None
    question: str | None = None


# Triggers of skills the owner added (not shipped with UniBrain) always rank after the shipped
# ones, so an installed pack cannot take over requests that a shipped skill answers.
ADDED_OFFSET = 100_000


@dataclass(frozen=True)
class Signals:
    """Every installed skill's triggers in rank order, and whom each skill yields to."""

    rules: tuple[tuple[str, re.Pattern[str]], ...]
    yields: dict[str, frozenset[str]]
    added: frozenset[str] = frozenset()
    """Skills the owner added; they never compete with a shipped skill's match."""


def signals(root: Path, available: set[str]) -> Signals:
    """The installed skills' triggers, cached until a manifest file changes."""
    folders = [f for f in skill_folders(root) if f.name in available]
    key = tuple((str(folder), _stamp(manifest.path(folder))) for folder in folders)
    cached = _CACHE.get(key)
    if cached is None:
        cached = _CACHE[key] = _read_signals(folders)
        while len(_CACHE) > 8:
            _CACHE.pop(next(iter(_CACHE)))
    return cached


_CACHE: dict[tuple[tuple[str, int], ...], Signals] = {}


def _stamp(path: Path) -> int:
    return path.stat().st_mtime_ns if path.is_file() else 0


def _read_signals(folders: list[Path]) -> Signals:
    ranked: list[tuple[int, str, re.Pattern[str]]] = []
    yields: dict[str, frozenset[str]] = {}
    added: set[str] = set()
    for folder in folders:
        parsed, problems, _ = manifest.read(folder)
        if problems:
            continue  # a skill with a broken manifest gets no routing until it is fixed
        shipped = TEMPLATE_SKILLS / folder.name
        offset = 0 if shipped.is_dir() else ADDED_OFFSET
        if offset:
            added.add(folder.name)
        if not parsed.triggers and offset == 0 and folder.resolve() != shipped.resolve():
            # A vault's copy made before triggers moved into manifests routes as shipped.
            parsed = manifest.read(shipped)[0]
        ranked += [(t.rank + offset, folder.name, t.pattern) for t in parsed.triggers]
        if parsed.yields_to:
            yields[folder.name] = parsed.yields_to
    ranked.sort(key=lambda item: (item[0], item[1]))
    return Signals(tuple((skill, rule) for _, skill, rule in ranked), yields, frozenset(added))


def _candidates(text: str, known: Signals) -> list[str]:
    """Keep separate signals. A narrower match inside a longer one is often the same signal."""
    text = text.replace("\u2019", "'")
    matches: dict[str, list[re.Match[str]]] = {}
    for skill, rule in known.rules:
        hits = list(rule.finditer(text))
        if hits:
            matches.setdefault(skill, []).extend(hits)

    active = set(matches)
    for skill, hits in matches.items():
        if all(
            any(
                enclosing.start() <= hit.start()
                and enclosing.end() >= hit.end()
                and enclosing.span() != hit.span()
                for other in known.yields.get(skill, ())
                for enclosing in matches.get(other, ())
            )
            for hit in hits
        ):
            active.discard(skill)

    if active & {"article", "video"} and all(
        hit[0].casefold() == "highlights" for hit in matches.get("book", [])
    ):
        active.discard("book")
    # "Save this article" is one capture request. A later capture signal can be independent.
    if (
        active & _SPECIALIZED_CAPTURE
        and _CAPTURE_WRAPPER.match(text)
        and len(matches.get("capture", [])) == 1
    ):
        active.discard("capture")
    if active - known.added:
        active -= known.added  # a shipped skill's match wins over any added skill
    if {"specialist", "decide"} <= active and re.search(r"\bor ask someone\b", text, re.I):
        # Asking for help is the named alternative within the same decision.
        active.discard("decide")
    return [skill for skill in matches if skill in active]


def _custom_matches(base: Path, available: frozenset[str], request: str) -> list[str]:
    """Match examples from enabled custom skills, with no partial guessing."""
    needle = " ".join(request.casefold().split())
    result = []
    for name in sorted(available):
        file = base / name / "examples.yaml"
        if not file.is_file():
            continue
        try:
            examples = read_yaml(file)
        except YAMLError:
            continue
        if isinstance(examples, list) and any(
            isinstance(entry, dict)
            and entry.get("skill") == name
            and isinstance(sample := entry.get("message"), str)
            and " ".join(sample.casefold().split()) == needle
            for entry in examples
        ):
            result.append(name)
    return result


def route(root: Path, request: str) -> Route:
    """Plan ordered requests or return one question and no executable steps."""
    return prepare_router(root)(request)


def prepare_router(root: Path) -> Callable[[str], Route]:
    """Reuse the same manifest snapshot for all examples in one listing."""
    base = skills_root(root)
    available = {
        folder.name
        for folder in skill_folders(root)
        if folder.name != ROUTER and NAME.fullmatch(folder.name)
    }
    known = signals(root, available)

    def recommend(request: str) -> Route:
        return _route(base, available, known, request)

    return recommend


def _route(base: Path, available: set[str], known: Signals, request: str) -> Route:
    invocation = _INVOCATION.match(request)
    if invocation:
        request = request[invocation.end() :]
    # Leave pasted material in its original clause. Mask quotations so their text cannot
    # create extra steps or supply the action keywords for the owner's request.
    masked = _QUOTED.sub(lambda match: re.sub(r"[^\n]", " ", match[0]), request).split("\n", 1)[0]
    parts = []
    start = 0
    for match in _CHAIN.finditer(masked):
        parts.append((request[start : match.start()].strip(), masked[start : match.start()]))
        start = match.end()
    parts.append((request[start:].strip(), masked[start:]))
    steps = []
    for index, (part, signal) in enumerate(parts):
        lead = part.split("\n", 1)[0]
        if _NEGATED.match(lead):
            return Route(question="What would you like me to do instead?")
        explicit = _EXPLICIT.match(lead.casefold())
        direct = _DIRECT_SKILL.match(lead.casefold()) if invocation and index == 0 else None
        if explicit:
            candidates = [explicit[1]] if explicit[1] in available else []
        elif direct and direct[1] in available:
            candidates = [direct[1]]
            part = part[direct.end() :].strip() or part
        else:
            candidates = _custom_matches(base, known.added, lead) or _candidates(signal, known)
        skill = candidates[0] if candidates else None
        if len(candidates) > 1:
            names = ", ".join(f"`{name}`" for name in candidates)
            return Route(
                suggestion=skill,
                question=f"I see {names}. Which should I run, and in what order?",
            )
        if skill is None or _UNSURE.search(signal.casefold()):
            suggestion = skill or ("ask" if "ask" in available else None)
            question = (
                f"I suggest `{suggestion}`. Is that what you want me to do?"
                if suggestion
                else "What would you like me to do with this?"
            )
            return Route(suggestion=suggestion, question=question)
        steps.append(Step(skill, part, f"Skill: {skill}"))
    return Route(steps=tuple(steps))
