"""Report or enforce line-count caps for UniBrain source and test files.

Usage:
    python tools/check_size.py            # report only (exit 0)
    python tools/check_size.py --strict   # exit 1 when a file over its cap is not in the baseline
    python tools/check_size.py --write-baseline

Files listed in ``tools/size_baseline.txt`` are known oversized files. The baseline may only
shrink: once a file drops under its cap, remove it from the list.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "tools" / "size_baseline.txt"
CAPS = {"src": 400, "tests": 500}
TARGETS = {"src": 250, "tests": 300}


def _area(path: Path) -> str:
    return "tests" if "tests" in path.relative_to(ROOT).parts else "src"


def _files() -> list[Path]:
    found = list((ROOT / "src").rglob("*.py")) + list((ROOT / "tests").rglob("*.py"))
    return sorted(p for p in found if "__pycache__" not in p.parts)


def _lines(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def oversized() -> list[tuple[str, int, int]]:
    """Return (relative path, lines, cap) for every file over its hard cap."""
    result = []
    for path in _files():
        cap = CAPS[_area(path)]
        count = _lines(path)
        if count > cap:
            result.append((path.relative_to(ROOT).as_posix(), count, cap))
    return result


def _baseline() -> set[str]:
    if not BASELINE.is_file():
        return set()
    return {line.strip() for line in BASELINE.read_text().splitlines() if line.strip()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--write-baseline", action="store_true")
    args = parser.parse_args(argv)

    over = oversized()
    if args.write_baseline:
        BASELINE.write_text("".join(f"{path}\n" for path, _, _ in over))
        print(f"Baseline written with {len(over)} files.")
        return 0

    known = _baseline()
    new = [item for item in over if item[0] not in known]
    for path, count, cap in sorted(over, key=lambda item: -item[1]):
        marker = "NEW " if (path, count, cap) in new else "    "
        print(f"{marker}{count:>6} / {cap}  {path}")
    print(f"{len(over)} files over cap ({len(new)} not in baseline). Targets: {TARGETS}.")
    return 1 if args.strict and new else 0


if __name__ == "__main__":
    sys.exit(main())
