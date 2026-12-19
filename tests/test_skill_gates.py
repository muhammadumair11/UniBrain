"""Every shipped skill passes the gates a new skill must pass (examples, length, own routing)."""

import shutil
from pathlib import Path

import pytest

from brain.features.skills.commands import tools
from brain.kernel.types.resolve import load_registry
from brain.onboarding import vault
from brain.skills import gates, registry
from brain.skills.registry import SkillCheck


@pytest.fixture(scope="module")
def checked(tmp_path_factory: pytest.TempPathFactory) -> dict[str, SkillCheck]:
    root = tmp_path_factory.mktemp("gates") / "vault"
    vault.create(root, vault.TEMPLATE_ROOT, "Reference", None)
    shutil.copytree(registry.TEMPLATE_SKILLS, root / registry.SKILLS)
    types = load_registry(root)
    return {
        folder.name: gates.apply(root, folder, registry.check(folder, types, tools()))
        for folder in registry.skill_folders(root)
    }


def test_all_shipped_skills_were_checked(checked: dict[str, SkillCheck]) -> None:
    shipped = [p for p in Path(registry.TEMPLATE_SKILLS).iterdir() if p.is_dir()]
    assert len(checked) == len([p for p in shipped if not p.name.startswith("_")]) >= 60


@pytest.mark.parametrize(
    "name",
    sorted(p.name for p in Path(registry.TEMPLATE_SKILLS).iterdir() if not p.name.startswith("_")),
)
def test_skill_passes_every_gate_without_warnings(
    checked: dict[str, SkillCheck], name: str
) -> None:
    result = checked[name]
    assert result.ok and not result.warnings, (result.problems, result.warnings)
