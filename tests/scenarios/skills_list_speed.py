"""`skills list` stays fast and inside the default output budget (it was 8 s before the cache)."""

import json
import sys
import time

from _check import check, finish
from _onboarded import cli

from brain.skills import registry

SHIPPED = len(
    [p for p in registry.TEMPLATE_SKILLS.iterdir() if p.is_dir() and not p.name.startswith("_")]
)

for attempt in ("cold", "warm"):
    start = time.perf_counter()
    listed = cli("skills", "list")
    took = time.perf_counter() - start
    size = len(json.dumps(listed).encode())
    check(
        f"{attempt}: lists the shipped skills",
        listed["ok"] and len(listed["data"]["skills"]) == SHIPPED,
    )
    # Coverage tracing slows every line several times over; the time limit only means
    # something without it.
    if "coverage" not in sys.modules:
        check(f"{attempt}: under 4 s", took < 4, f"{took:.2f}s")
    check(f"{attempt}: not truncated", not listed.get("truncated"), size)
finish()
