"""The AI evaluation scenarios (``tests/evals``) are well formed: every skill and command they
name exists, and each message routes to the skill it names. Running them needs a model."""

from pathlib import Path

import pytest

from brain.app import registry
from brain.kernel.blocks.yaml_text import read_yaml
from brain.skills import registry as skills
from brain.skills import routing

HERE = Path(__file__).resolve().parent / "evals"
SCENARIOS = read_yaml(HERE / "scenarios.yaml")
OWNER_COMMANDS = {"setup_status", "manage_plan", "manage_decide"}  # CLI commands before the bus


def test_scenarios_have_unique_ids_and_expectations() -> None:
    ids = [s["id"] for s in SCENARIOS]
    assert len(ids) == len(set(ids)) >= 12
    assert all(s.get("must_call") or s.get("must_not") for s in SCENARIOS)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
def test_named_skills_and_commands_exist_and_route(scenario: dict) -> None:
    known = set(registry.load()) | OWNER_COMMANDS
    assert set(scenario.get("must_call", [])) <= known
    if skill := scenario.get("skill"):
        assert (Path(skills.TEMPLATE_SKILLS) / skill / "SKILL.md").is_file()
        routed = routing.route(Path(skills.TEMPLATE_SKILLS).parents[2], scenario["message"])
        first = routed.steps[0].skill if routed.steps else routed.suggestion
        # Routed straight to it, or offered when the router asks which skill to run.
        assert first == skill or f"`{skill}`" in (routed.question or ""), (first, routed.question)
