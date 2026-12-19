"""Whole journeys, each in its own process (``tests/scenarios``).

A scenario sets up a fake machine and patches globals for its whole process, so it runs through
``_launch.py``, which installs the test guards first. It passes when it exits 0 with no FAIL line.
Run only these with ``pytest -m scenario``; skip them with ``-m "not scenario"``.
"""

import socket
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent / "scenarios"
REPO = HERE.parents[1]
SCENARIOS = sorted(p for p in HERE.glob("*.py") if not p.name.startswith("_"))


@pytest.mark.scenario
@pytest.mark.parametrize("scenario", SCENARIOS, ids=[p.stem for p in SCENARIOS])
def test_scenario(scenario: Path) -> None:
    if scenario.stem == "mcp_stdio" and sys.platform == "win32":
        # Windows asyncio uses loopback for its wakeup socket. If connect is forbidden,
        # socketpair can hang in accept before the scenario's async timeout even starts.
        try:
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen(1)
                with socket.create_connection(listener.getsockname(), timeout=3):
                    pass
        except PermissionError:
            pytest.skip("Windows asyncio requires loopback sockets, blocked in this environment.")
    run = subprocess.run(
        [sys.executable, str(HERE / "_launch.py"), str(scenario)],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    failed = [line for line in run.stdout.splitlines() if line.startswith("FAIL")]
    assert run.returncode == 0 and not failed, (failed or run.stdout[-3000:]) and (
        "\n".join(failed) + "\n" + run.stdout[-2000:] + run.stderr[-3000:]
    )
