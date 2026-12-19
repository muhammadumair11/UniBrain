"""Command parameters as the CLI sees them, and legacy argv forms kept working."""

import inspect
from typing import get_args, get_type_hints

from brain.app.command import Command


def parameters(cmd: Command) -> list[inspect.Parameter]:
    hints = get_type_hints(cmd.handler)
    params = list(inspect.signature(cmd.handler).parameters.values())
    if not cmd.local:
        params = params[1:]  # Session comes from the dispatcher, never user input.
    return [p.replace(annotation=hints[p.name]) for p in params]


def normalize(argv: list[str], commands: dict[str, Command]) -> list[str]:
    """Rewrite legacy argument forms into what the generated Typer app accepts."""
    argv = list(argv)
    # Preserve the legacy '--types a b' form alongside Typer's repeated options.
    start = 0
    while start < len(argv) and argv[start].startswith("--"):
        start += 1 if argv[start] in {"--json", "--version", "--help"} else 2
    selected = next(
        (
            cmd
            for cmd in sorted(commands.values(), key=lambda c: len(c.name.split()), reverse=True)
            if argv[start : start + len(cmd.name.split())] == cmd.name.split()
        ),
        None,
    )
    if selected:
        list_flags = {
            "--" + p.name.replace("_", "-")
            for p in parameters(selected)
            if p.kind == inspect.Parameter.KEYWORD_ONLY
            and (p.annotation == list[str] or list[str] in get_args(p.annotation))
        }
        expanded = []
        i = 0
        while i < len(argv):
            flag = argv[i]
            if flag in list_flags:
                i += 1
                while i < len(argv) and not argv[i].startswith("--"):
                    expanded.extend([flag, argv[i]])
                    i += 1
            else:
                expanded.append(flag)
                i += 1
        argv = expanded
    if argv[:1] == ["template"] and "--json" in argv:
        argv[argv.index("--json") : argv.index("--json") + 1] = ["--format", "json"]
    return argv
