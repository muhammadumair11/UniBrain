"""Quality gates a skill passes before it is offered: enough examples, a readable size, and
examples that really route to it. ``skills test`` and ``skills list`` add these to the checks.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from brain.kernel.blocks.yaml_text import read_yaml
from brain.skills import routing
from brain.skills.registry import LEGACY_ROUTER, ROUTER, SkillCheck, skills_root

MIN_EXAMPLES = 3
MAX_LINES = 200


def apply(
    root: Path,
    folder: Path,
    check: SkillCheck,
    *,
    router: Callable[[str], routing.Route] | None = None,
) -> SkillCheck:
    """Add the gates' problems to ``check``; routing is tested only for installed skills."""
    if check.name in {ROUTER, LEGACY_ROUTER} or not (folder / "SKILL.md").is_file():
        return check
    lines = (folder / "SKILL.md").read_text(encoding="utf-8").count("\n") + 1
    if lines > MAX_LINES:
        check.problems.append(f"SKILL.md has {lines} lines; keep it to {MAX_LINES}")
    if check.examples < MIN_EXAMPLES:
        check.problems.append(f"examples.yaml needs at least {MIN_EXAMPLES} example messages")
    elif folder.parent.resolve() == skills_root(root).resolve():
        recommend = router or routing.prepare_router(root)
        for entry in read_yaml(folder / "examples.yaml"):
            result = recommend(entry["message"])
            first = result.steps[0].skill if result.steps else None
            if check.name not in {first, result.suggestion}:
                to = first or result.suggestion or "no skill"
                check.problems.append(f"example routes to {to}: {entry['message'][:60]}")
    else:
        check.warnings.append("routing is checked once the skill is installed")
    check.ok = not check.problems
    return check
