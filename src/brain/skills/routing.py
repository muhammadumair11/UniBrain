"""Read-only first-choice recommendations for the conversational router."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from brain.skills.registry import NAME, ROUTER, TEMPLATE_SKILLS, skill_folders, skills_root

# Order supplies the first suggestion when multiple independent requests compete.
RULES = tuple(
    (skill, re.compile(signal, re.IGNORECASE))
    for skill, signal in (
        ("skill-install", r"\b(?:install|enable|add|import)\b.*\bskill\b|\bskill\b.*\binstall\b"),
        (
            "skill-maker",
            r"\b(?:make|create|build|design|write)\b.*\bskill\b|^whenever\b.*\b(?:save|log|"
            r"record)\b",
        ),
        (
            "premortem",
            r"\bpre[- ]?mortem\b|\b(?:imagine|suppose|pretend)\b.*\b(?:fail|failed|flopped|"
            r"collapsed)\b|\b(?:go wrong|might derail|fall apart)\b",
        ),
        (
            "specialist",
            r"\b(?:hire|outsource|specialist|professional|expert help|delegate)\b|\b(?:myself|"
            r"our own)\b.*\?|\bor ask someone\b",
        ),
        (
            "review",
            r"\b(?:review queue|pending proposals?|awaiting|waiting for me)\b|"
            r"\bneeds? my approval\b|\b(?:needs?|pending)\b.*\b(?:sign-off|approval)\b",
        ),
        (
            "setup",
            r"\b(?:onboarding|onboard|get started|first[- ]run|"
            r"set up (?:my|this|the) (?:uni-?brain|brain|vault))\b",
        ),
        (
            "dial",
            r"\b(?:be more creative|be stricter|stop disagreeing|critic dial|criticism level|"
            r"turn down the critic|creative mode|less blunt|more direct)\b",
        ),
        (
            "weekly",
            r"\b(?:weekly review|weekly recap|week in review|review my week|how did (?:this|"
            r"my) week go|review the past week|week wrap[- ]up|sum up my week)\b",
        ),
        (
            "blindspots",
            r"\b(?:blind spots?|what am i missing|what have i been ignoring|"
            r"what am i overlooking|what did i overlook|what(?:'s| is) missing from)\b",
        ),
        (
            "mirror",
            r"\b(?:reflect .* back|think out loud|mirror mode|mirror my|just listen|"
            r"let me vent|hear myself think|play back what i)\b",
        ),
        (
            "portrait",
            r"\b(?:who am i becoming|how i work|how do i actually|about myself i might not|"
            r"live by my values|say about me|patterns in my|what kind of person|"
            r"personal portrait|where does my time go)\b",
        ),
        (
            "aspire",
            r"\b(?:aspiration|who i want to become|i want to be someone|"
            r"i want to become someone|person i want to be|person i hope to become|"
            r"future self)\b",
        ),
        (
            "who-can-help",
            r"\bwho\b.*\b(?:help|introduce|knows|could ask|can i ask|could advise|"
            r"should i ask)\b|\b(?:i(?:'m| am) stuck|second opinion)\b|"
            r"\bi need\b.*\bno budget\b",
        ),
        (
            "ask",
            r"^\s*(?:please\s+)?send me (?:a |the )?(?:summary|recap|list)\b",
        ),
        (
            "outreach",
            r"^(?:(?:please|could you|can you|draft|write)\s+)*(?:a\s+|an\s+)?(?:message|"
            r"email|send|text|reach out|follow up with)\b",
        ),
        (
            "critic",
            r"\b(?:i think i should|am i right|my plan is|tear apart|be brutal|push back|"
            r"poke holes|stress[- ]test|challenge my|i've decided)\b",
        ),
        (
            "decide",
            r"\b(?:decide between|choose between|help me decide|weigh .* against|"
            r"compare .* against|torn between)\b|\bshould (?:i|we)\b.*\bor\b",
        ),
        (
            "apply",
            r"\b(?:apply|applying|job posting|application essay|application deadline|"
            r"application form|cover letter|personal statement)\b",
        ),
        (
            "ask",
            r"\b(?:what did (?:i|we) decide|when did i last|what have i learned|"
            r"what do my notes|what did my notes|what do we know|remind me what|look up|"
            r"find my|search my)\b",
        ),
        (
            "people",
            r"\b(?:who is|who was|what do i know about)\s+(?-i:[A-Z])|"
            r"\b(?:who was the|person record|contact record|works at)\b",
        ),
        (
            "conversation",
            r"\b(?:had coffee with|chat with|talked (?:to|with)|call with|meeting notes|"
            r"spoke (?:to|with)|chatted with|met with|call recap|chat log|call summary)\b|"
            r"\bsave what\b.*\b(?:said|told)\b",
        ),
        (
            "video",
            r"\b(?:watched|youtube|video|webinar|lecture transcript|transcript of the lecture|"
            r"recorded talk)\b",
        ),
        ("book", r"\b(?:chapter|book|reading notes|finished .* here are my notes)\b"),
        (
            "article",
            r"\b(?:article|blog post|research paper|paper i want|journal paper|editorial)\b",
        ),
        ("book", r"\bhighlights\b"),
        (
            "garden",
            r"\b(?:gardener|tidy|organise my notes|organize my notes|duplicate notes|"
            r"split long notes|clean up my vault)\b",
        ),
        (
            "ideate",
            r"\b(?:give me .*ideas|ideas for|brainstorm|how could i make|come up with|"
            r"generate .*ideas|suggest .*ideas)\b",
        ),
        (
            "clarify",
            r"\b(?:all over the place|untangle|brain dump|sort out my thoughts|"
            r"organize my thoughts|make sense of my thoughts|jumbled thoughts)\b",
        ),
        (
            "journal",
            r"\b(?:today i|end of day|i'm feeling|i am feeling|journal|dear diary|log my day|"
            r"day recap)\b",
        ),
        (
            "capture",
            r"\b(?:remember|note this|save|jot down|write down|keep a note|record the fact)\b",
        ),
        (
            "ask",
            r"^(?:hi|hello|hey)[.! ]*$|^\s*(?:can you explain|could you explain|how does|"
            r"what causes|what is|what do i know about)\b",
        ),
    )
)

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
_NESTED_SIGNALS = {
    "ask": {"blindspots", "people"},
    "capture": {"conversation", "skill-maker"},
    "journal": {"article", "skill-install"},
    "outreach": {"ask"},
}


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


def _candidates(text: str, available: set[str]) -> list[str]:
    """Keep separate signals. A narrower match inside a longer one is often the same signal."""
    text = text.replace("\u2019", "'")
    matches: dict[str, list[re.Match[str]]] = {}
    for skill, rule in RULES:
        if skill in available:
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
                for other in _NESTED_SIGNALS.get(skill, ())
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
    if {"specialist", "decide"} <= active and re.search(r"\bor ask someone\b", text, re.I):
        # Asking for help is the named alternative within the same decision.
        active.discard("decide")
    return [skill for skill in matches if skill in active]


def _custom_matches(base: Path, available: set[str], request: str) -> list[str]:
    """Match examples from enabled custom skills, with no partial guessing."""
    needle = " ".join(request.casefold().split())
    result = []
    for name in sorted(available):
        file = base / name / "examples.yaml"
        if (TEMPLATE_SKILLS / name).is_dir() or not file.is_file():
            continue
        try:
            examples = YAML(typ="safe").load(file.read_text(encoding="utf-8"))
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
    base = skills_root(root)
    available = {
        folder.name
        for folder in skill_folders(root)
        if folder.name != ROUTER and NAME.fullmatch(folder.name)
    }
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
            candidates = _custom_matches(base, available, lead) or _candidates(signal, available)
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
