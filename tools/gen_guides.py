"""Generate the AI instruction files that must follow one source, and check they still do.

* ``.github/copilot-instructions.md`` is ``docs/ai/START.md`` with a generated-file note.
  (``AGENTS.md``, ``CLAUDE.md`` and ``GEMINI.md`` are written per installation by setup's
  ``client-connect`` step from the same file; git ignores them.)
* ``docs/ai/FOUNDATION.md`` keeps its hand-written contract; the command reference between the
  two markers below is generated from the command registry, so it lists the real commands.
* Every command named in backticks in either guide, and in the shipped skills, must exist in its
  CLI spelling.

Run ``uv run python tools/gen_guides.py`` to write, ``--check`` to fail when anything is stale.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START = ROOT / "docs/ai/START.md"
FOUNDATION = ROOT / "docs/ai/FOUNDATION.md"
COPILOT = ROOT / ".github/copilot-instructions.md"
SKILLS = ROOT / "template/_brain/skills"
NOTE = "<!-- Generated from docs/ai/START.md by tools/gen_guides.py. Edit that file instead. -->"
BEGIN = "<!-- Generated command reference: tools/gen_guides.py. Do not edit by hand. -->"
END = "<!-- End of generated command reference -->"


def _commands() -> dict[str, object]:
    sys.path.insert(0, str(ROOT / "src"))
    import brain.interfaces.declarations  # noqa: F401 - registers the local commands
    from brain.app import registry

    return dict(registry.load())


def reference(commands: dict[str, object]) -> str:
    """The generated section: every command, grouped, with how a decision is made."""
    lines = [
        BEGIN,
        "## Command reference",
        "",
        "Every command, as the CLI spells it (`uv run unibrain NAME`). *Decided in chat*: an AI",
        "call returns a preview that the owner's words in chat decide (`action decide`).",
        "*Private input*: the owner types it in a private window or their own terminal.",
        "*Local*: runs on this computer outside the vault's command bus.",
        "",
    ]
    groups: dict[str, list[str]] = {}
    for name in sorted(commands):
        groups.setdefault(name.split()[0] if " " in name else "", []).append(name)
    for group in sorted(groups, key=lambda key: (key != "", key)):
        lines.extend((f"### {group}" if group else "### Single commands", ""))
        for name in groups[group]:
            command = commands[name]
            marks = [
                label
                for label, flag in (
                    ("decided in chat", getattr(command, "requires_confirmation", False)),
                    ("private input", getattr(command, "private_input", False)),
                    ("local", getattr(command, "local", False)),
                )
                if flag
            ]
            suffix = f" *({', '.join(marks)})*" if marks else ""
            lines.append(f"- `{name}`: {getattr(command, 'description', '').strip()}{suffix}")
        lines.append("")
    lines.append(END)
    return "\n".join(lines) + "\n"


def with_reference(text: str, section: str) -> str:
    if BEGIN in text:
        head, _, rest = text.partition(BEGIN)
        _, _, tail = rest.partition(END + "\n")
        return head + section + tail
    return text.rstrip("\n") + "\n\n" + section


def unknown_names(text: str, commands: dict[str, object]) -> list[str]:
    """Backticked command names that are not real commands in their CLI spelling."""
    groups = {name.split()[0] for name in commands if " " in name}
    found = []
    hand_written = text.partition(BEGIN)[0] + text.partition(END)[2]
    for span in re.findall(r"`([^`\n]+)`", hand_written):
        words = re.sub(r"^(uv run )?unibrain (--[a-z-]+ (\S+ )?)*", "", span).split()
        if not words:
            continue
        first = words[0]
        spaced = first.replace("_", " ")
        if "_" in first and first not in commands and spaced in commands:
            found.append(f"`{span}`: write `{spaced}`")
        elif (
            first in groups
            and first not in commands
            and (
                len(words) > 1
                and words[1][0].isalpha()
                and words[1].islower()
                and f"{first} {words[1]}" not in commands
            )
        ):
            found.append(f"`{span}`: no such command")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail when a file is stale")
    check = parser.parse_args().check
    commands = _commands()
    start = START.read_text(encoding="utf-8")
    wanted = {
        COPILOT: NOTE + "\n" + start,
        FOUNDATION: with_reference(FOUNDATION.read_text(encoding="utf-8"), reference(commands)),
    }
    sources = [(START, start), (FOUNDATION, wanted[FOUNDATION])]
    docs = [
        ROOT / "README.md",
        ROOT / "CONTRIBUTING.md",
        *sorted((ROOT / "docs/guides").glob("*.md")),
    ]
    docs += sorted(SKILLS.rglob("*.md"))
    sources += [(path, path.read_text(encoding="utf-8")) for path in docs]
    problems = [
        f"{path.relative_to(ROOT)}: {issue}"
        for path, text in sources
        for issue in unknown_names(text, commands)
    ]
    for path, text in wanted.items():
        current = path.read_text(encoding="utf-8") if path.is_file() else None
        if current != text:
            if check:
                problems.append(f"{path.relative_to(ROOT)} is stale: run tools/gen_guides.py")
            else:
                path.write_text(text, encoding="utf-8")
                print(f"wrote {path.relative_to(ROOT)}")
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
