"""Capture how skills are checked and routed, before triggers move into the skill manifests.

Writes ``skills.json`` into the output folder (default ``reference/``):

* ``checks``: ``registry.check`` for every template skill (problems, warnings, example counts).
* ``routes``: ``routing.route`` for a corpus: every example message, every quoted line in each
  skill's "Use when" and "Do not use when" lists, and those lines chained, negated, quoted,
  prefixed with ``--unibrain``, or naming a skill explicitly.
* ``table``: the routing table written into the vault's instructions.

Runs against a temporary vault created from the template. Run
``uv run python tools/capture_skills.py [--out FOLDER]``.
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from capture_setup import PASSWORD, _clean, _sandbox  # noqa: E402

QUOTED_LINE = re.compile(r'^\s*-\s*"(.+)"\s*$')


def corpus(skills: Path) -> list[str]:
    from brain.kernel.blocks.yaml_text import read_yaml

    found: list[str] = []
    for folder in sorted(p for p in skills.iterdir() if p.is_dir()):
        text = (
            (folder / "SKILL.md").read_text(encoding="utf-8")
            if (folder / "SKILL.md").is_file()
            else ""
        )
        found += [m.group(1) for line in text.splitlines() if (m := QUOTED_LINE.match(line))]
        examples = folder / "examples.yaml"
        if examples.is_file():
            found += [e["message"] for e in read_yaml(examples) or [] if isinstance(e, dict)]
    base = list(dict.fromkeys(found))
    extra = []
    for first, second in itertools.pairwise(base):
        extra.append(f"{first} and then {second.lower()}")
    for line in base[:40]:
        extra += [f"don't {line.lower()}", f'he wrote "{line}"', f"--unibrain {line}"]
    extra += [
        "use capture to keep this",
        "run weekly",
        "--unibrain journal today I walked",
        "either ask or capture, not sure whether",
        "hi",
        "hello!",
        "Remember the article about caching",
        "Save this article on Rust and then brainstorm ideas for a talk",
        "Should I hire a designer or ask someone I know?",
        "I watched a talk with highlights",
        "Book the trip to Paris",
        "Book a flight to Karachi",
        "Remember my flight is at 9",
    ]
    # Every message the saved reference already holds stays in the corpus, so adding skills
    # never drops a message that was checked before.
    saved = ROOT / "reference/skills.json"
    kept = list(json.loads(saved.read_text(encoding="utf-8"))["routes"]) if saved.is_file() else []
    return list(dict.fromkeys(base + extra + kept))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "reference")
    out = parser.parse_args().out
    from brain.kernel.types.resolve import load_registry
    from brain.onboarding import vault
    from brain.skills import registry, routing

    with tempfile.TemporaryDirectory(prefix="unibrain-reference-") as name:
        temp = Path(name).resolve()
        with _sandbox(temp / "s"):
            root = temp / "vault"
            vault.create(root, vault.TEMPLATE_ROOT, "Reference Owner", PASSWORD)
            types = load_registry(root)
            from brain.features.skills.commands import tools as skill_tools

            tools = skill_tools()
            skills = registry.skills_root(root)
            checks = {c.name: c.as_dict() for c in registry.check_all(root, types, tools)}
            routes: dict[str, Any] = {}
            for message in corpus(skills):
                result = routing.route(root, message)
                routes[message] = {
                    "steps": [[s.skill, s.request] for s in result.steps],
                    "suggestion": result.suggestion,
                    "question": result.question,
                }
            data = {
                "checks": checks,
                "routes": routes,
                "table": registry.routing_table(root),
                "count": len(routes),
            }
            data = _clean(data, temp)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "skills.json"
    path.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    print(f"wrote {path} ({len(routes)} routed messages)")


if __name__ == "__main__":
    main()
