"""Compare two reference captures, ignoring IDs, timestamps and temporary paths.

Usage: ``uv run python tools/compare_reference.py OLD_FOLDER NEW_FOLDER``. Exits 1 on any
difference and prints the first differing lines of each file.
"""

from __future__ import annotations

import difflib
import re
import sys
from pathlib import Path

VOLATILE = [
    (re.compile(r"\bcs_[0-9a-f]{32}\b"), "<cli-session>"),
    (re.compile(r"\b[cp]_[0-9A-Z]{26}\b"), "<id>"),
    (re.compile(r"\b[0-9A-Z]{26}\b"), "<ulid>"),
    (re.compile(r"\b[a-z]_[0-9a-f]{32}\b"), "<uuid-id>"),
    (re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?([+-]\d{2}:\d{2}|Z)?"), "<time>"),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), "<date>"),
    (re.compile(r"/[^\"\s]*unibrain-reference-[^/\"\s]+"), "<tmp>"),
    (re.compile(r"\b[0-9a-f]{64}\b"), "<sha256>"),
    (re.compile(r"\b[0-9a-f]{32}\b"), "<hex32>"),
    # Tool versions differ between machines (CI runs Linux and Windows too).
    (re.compile(r"\b(Python|SQLite) \d+\.\d+\.\d+"), r"\1 <version>"),
]


SCORE = re.compile(r'("(?:score|activation|recency)": )(-?\d+\.\d+)')


def normalise(text: str) -> list[str]:
    # Only paths rooted in a known fixture or this checkout are portable.
    # Preserve arbitrary vault prose, shell snippets and other backslash escapes.
    root = Path(__file__).resolve().parents[1]
    for prefix, label in ((str(sys.executable), "<python>"), (str(root), "<repo>")):
        for width in (8, 4, 2, 1):
            text = text.replace(prefix.replace("\\", "\\" * width), label)
    text = re.sub(r'(?i)[a-z]:\\\\+[^"\n]*?unibrain-reference-[a-z0-9_-]+', "<tmp>", text)
    text = text.replace(r"\r\n", r"\n")
    text = re.sub(
        r'(?:<repo>|<tmp>)(?:\\\\+[^\\\r\n"/,]+|/[^\\\r\n"/,]+)+',
        lambda m: re.sub(r"\\\\+", "/", m[0]),
        text,
    )
    text = re.sub(r"(_brain/changelog/)\d{4}-\d{2}\.jsonl", r"\1<month>.jsonl", text)
    text = re.sub(r"<repo>/\.venv/(?:Scripts/python\.exe|bin/python)", "<python>", text)
    for pattern, replacement in VOLATILE:
        text = pattern.sub(replacement, text)
    text = text.replace("<tmp>/reference-checkout/", "<repo>/")
    text = re.sub(
        r"(?i)(?:[a-z]:)?[\\/]+nonexistent[\\/]+(?:template[\\/]+_brain[\\/]+types|dir[\\/]+atlas\.html)",
        lambda match: re.sub(r"[\\/]+", "/", re.sub(r"^[a-zA-Z]:", "", match[0])),
        text,
    )
    # Ranking scores include a time-based recency term. Their values drift slightly between
    # runs, so only the order of ranked items (still in the text) is compared.
    text = SCORE.sub(lambda m: f"{m.group(1)}<score>", text)
    return text.splitlines()


def compare(old: Path, new: Path) -> int:
    failures = 0
    names = sorted({p.name for p in old.glob("*.json")} | {p.name for p in new.glob("*.json")})
    for name in names:
        a, b = old / name, new / name
        if not (a.is_file() and b.is_file()):
            print(f"MISSING {name}")
            failures += 1
            continue
        diff = list(
            difflib.unified_diff(
                normalise(a.read_text(encoding="utf-8")),
                normalise(b.read_text(encoding="utf-8")),
                str(a),
                str(b),
                lineterm="",
                n=1,
            )
        )
        if diff:
            failures += 1
            print(f"DIFF {name} ({len(diff)} lines)")
            print("\n".join(diff[:40]))
        else:
            print(f"same {name}")
    return 1 if failures else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    sys.exit(compare(Path(sys.argv[1]), Path(sys.argv[2])))
