"""Coverage gates (plan/11): the whole engine, and the stricter core packages.

Run after the tests with coverage: ``uv run pytest tests --cov`` then
``uv run python tools/check_coverage.py``. Exits 1 when a gate is missed.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

GATES = {"src/brain/": 80.0, "src/brain/kernel/": 90.0, "src/brain/features/governance/": 90.0}


def main() -> int:
    with tempfile.TemporaryDirectory() as folder:
        report = Path(folder) / "coverage.json"
        subprocess.run(
            [sys.executable, "-m", "coverage", "json", "-q", "-o", str(report)], check=True
        )
        files = json.loads(report.read_text(encoding="utf-8"))["files"]
    failed = False
    for prefix, minimum in GATES.items():
        chosen = [v["summary"] for path, v in files.items() if prefix in Path(path).as_posix()]
        statements = sum(s["num_statements"] for s in chosen)
        covered = sum(s["covered_lines"] for s in chosen)
        percent = 100.0 * covered / statements if statements else 0.0
        ok = percent >= minimum
        failed |= not ok
        print(f"{'ok  ' if ok else 'FAIL'} {prefix:34} {percent:5.1f}% (gate {minimum:.0f}%)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
