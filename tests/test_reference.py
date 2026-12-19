"""The engine still behaves as recorded in ``reference/`` (the P0 reference data, kept current).

Each ``tools/capture_*.py`` script drives the engine on a fake machine and writes JSON; one test
per script runs it in its own process (with the test guards) and compares each file it writes
with the saved one, ignoring IDs, times and temporary paths. An intended
change is accepted by re-running the capture into ``reference/`` and reviewing the diff.
"""

import difflib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
REFERENCE = REPO / "reference"
# The slow policy-path part runs as this many slices beside everything else.
SHARDS = 4

# Which reference files each capture writes: "script" or "script:part" (the slow policy-path
# part of capture_reference runs beside the rest).
CAPTURES = {
    "reference:main": (
        "cli.json",
        "commands.json",
        "context.json",
        "dispatch.json",
        "policy_matrix.json",
        "registry.json",
        "session.json",
        "types.json",
    ),
    **{f"reference:policy-paths:{k}/{SHARDS}": () for k in range(1, SHARDS + 1)},
    "setup": ("setup.json",),
    "clients": ("clients.json",),
    "onboarding": ("onboarding.json",),
    "manage": ("manage.json",),
    "skills": ("skills.json",),
}
LAUNCH = REPO / "tests/scenarios/_launch.py"

_spec = importlib.util.spec_from_file_location("compare", REPO / "tools/compare_reference.py")
assert _spec and _spec.loader
compare = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(compare)


def _capture(folder: Path, capture: str) -> None:
    name, _, part = capture.partition(":")
    part, _, shard = part.partition(":")
    extra = (["--part", part] if part else []) + (["--shard", shard] if shard else [])
    script = REPO / f"tools/capture_{name}.py"
    run = subprocess.run(
        [sys.executable, str(LAUNCH), str(script), "--out", str(folder), *extra],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    assert run.returncode == 0, f"capture failed:\n{run.stdout[-2000:]}{run.stderr[-3000:]}"


def _differences(name: str, fresh_text: str) -> list[str]:
    old = compare.normalise((REFERENCE / name).read_text(encoding="utf-8"))
    new = compare.normalise(fresh_text)
    return list(difflib.unified_diff(old, new, f"reference/{name}", "fresh", lineterm="", n=1))


@pytest.mark.scenario
@pytest.mark.parametrize("capture", sorted(c for c in CAPTURES if CAPTURES[c]))
def test_fresh_capture_matches_reference(tmp_path: Path, capture: str) -> None:
    _capture(tmp_path, capture)
    assert sorted(p.name for p in tmp_path.glob("*.json")) == sorted(CAPTURES[capture])
    diffs = []
    for name in CAPTURES[capture]:
        diffs += _differences(name, (tmp_path / name).read_text(encoding="utf-8"))
    assert not diffs, "\n".join(diffs[:80])


@pytest.mark.scenario
@pytest.mark.parametrize("shard", range(1, SHARDS + 1))
def test_policy_path_slice_matches_reference(tmp_path: Path, shard: int) -> None:
    """Each slice of policy_paths.json matches the same slice of the saved file."""
    _capture(tmp_path, f"reference:policy-paths:{shard}/{SHARDS}")
    fresh = json.loads((tmp_path / "policy_paths.json").read_text(encoding="utf-8"))
    saved = json.loads((REFERENCE / "policy_paths.json").read_text(encoding="utf-8"))
    size = -(-len(saved["cases"]) // SHARDS)
    expected = {"cases": saved["cases"][(shard - 1) * size : shard * size]}
    if shard == 1:
        expected |= {k: v for k, v in saved.items() if k != "cases"}
    old = compare.normalise(json.dumps(expected, indent=2, sort_keys=True))
    new = compare.normalise(json.dumps(fresh, indent=2, sort_keys=True))
    diff = list(difflib.unified_diff(old, new, "reference slice", "fresh", lineterm="", n=1))
    assert not diff, "\n".join(diff[:80])


def test_every_reference_file_has_a_capture() -> None:
    written = sorted(
        [name for names in CAPTURES.values() for name in names] + ["policy_paths.json"]
    )
    assert written == sorted(p.name for p in REFERENCE.glob("*.json"))
