"""The repository's own rules: file size caps, no import loops, import contracts, guide command
names and links. Lint (ruff) and types (mypy) run separately (see CONTRIBUTING)."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
BIN = Path(sys.executable).parent
RULES = {
    "size caps": [sys.executable, "tools/check_size.py", "--strict"],
    "no import loops": [sys.executable, "tools/check_loops.py", "--strict"],
    "guides name real commands": [sys.executable, "tools/gen_guides.py", "--check"],
    "links resolve": [sys.executable, "tools/check_links.py"],
    "import contracts": [shutil.which("lint-imports", path=str(BIN)) or "lint-imports"],
}


@pytest.mark.parametrize("rule", sorted(RULES))
def test_rule_holds(rule: str) -> None:
    run = subprocess.run(
        RULES[rule], cwd=REPO, capture_output=True, text=True, timeout=600, check=False
    )
    assert run.returncode == 0, run.stdout[-3000:] + run.stderr[-2000:]
