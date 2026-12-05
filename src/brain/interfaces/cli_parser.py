"""Typer adapter: one function declaration serves CLI help, parsing and the engine."""

import argparse
import inspect
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, cast, get_args, get_origin, get_type_hints

import typer

from brain import __version__
from brain.interfaces.command_registry import COMMANDS, LOCAL_COMMANDS, Command
from brain.interfaces.local_commands import registered


class ArgumentError(ValueError):
    pass


def input_records(raw: str) -> list[Any]:
    value = input_record(raw)
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, list):
        raise ArgumentError("Give the records as a JSON array: [{...}, {...}].")
    return value


def input_record(raw: Any) -> Any:
    if not isinstance(raw, str):
        return raw
    if raw == "@-":
        raw = sys.stdin.read()
    elif raw.startswith("@"):
        raw = Path(raw[1:]).read_text(encoding="utf-8-sig")
    return json.loads(raw) if raw.lstrip().startswith(("{", "[")) else raw


def _parameters(cmd: Command) -> list[inspect.Parameter]:
    hints = get_type_hints(cmd.handler)
    params = list(inspect.signature(cmd.handler).parameters.values())
    if cmd.name not in LOCAL_COMMANDS:
        params = params[1:]  # Session comes from the dispatcher, never user input.
    return [p.replace(annotation=hints[p.name]) for p in params]


class Parser:
    """Compatibility facade for callers; all actual parsing is performed by Typer."""

    def parse_args(self, args: list[str] | None = None) -> argparse.Namespace:
        registered()
        values: dict[str, Any] = {
            "_command": "onboarding",
            "vault": None,
            "client": None,
            "acting_role": None,
            "json": False,
        }
        app = typer.Typer(add_completion=False, pretty_exceptions_enable=False)

        def global_options(
            ctx: typer.Context,
            vault: Path | None = None,
            client: str | None = None,
            acting_role: str | None = None,
            json: bool = False,
            max_bytes: int | None = None,
            version: bool = False,
        ) -> None:
            if version:
                typer.echo(f"unibrain {__version__}")
                raise typer.Exit()
            values.update(vault=vault, client=client, acting_role=acting_role, json=json)
            if max_bytes is not None:
                values["max_bytes"] = max_bytes

        app.callback(invoke_without_command=True)(global_options)
        commands = {**COMMANDS, **LOCAL_COMMANDS}
        groups: dict[str, typer.Typer] = {}
        parents = {name.split()[0] for name in commands if " " in name}

        for group in sorted(parents):
            child = typer.Typer(
                invoke_without_command=group in commands,
                no_args_is_help=group not in commands,
                add_completion=False,
            )
            groups[group] = child
            app.add_typer(child, name=group)

        def attach(cmd: Command) -> None:
            converters: dict[str, Callable[[Any], Any]] = {}

            def callback(**kwargs: Any) -> None:
                ctx = kwargs.pop("ctx")
                if ctx.invoked_subcommand:
                    return
                values["_command"] = cmd.name
                for key, value in kwargs.items():
                    if value is not None or (cmd.name in LOCAL_COMMANDS and key != "ctx"):
                        values[key] = converters.get(key, lambda x: x)(value)

            params = [
                inspect.Parameter(
                    "ctx", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=typer.Context
                )
            ]
            for p in _parameters(cmd):
                annotation, default = p.annotation, p.default
                choices = get_args(annotation) if get_origin(annotation) is Literal else ()
                if choices:

                    def choice(value: str, options: tuple[Any, ...] = choices) -> str:
                        if value not in options:
                            raise ArgumentError(f"Choose one of: {', '.join(map(str, options))}")
                        return value

                    annotation, converters[p.name] = str, choice
                elif annotation is Any:
                    annotation, converters[p.name] = str, json.loads
                elif get_origin(annotation) in {dict, list} or any(
                    get_origin(t) in {dict, list} for t in get_args(annotation)
                ):
                    if (annotation == list[str] or list[str] in get_args(annotation)) and not (
                        cmd.name == "onboarding_cv" and p.name == "excerpts"
                    ):
                        annotation = list[str]
                    else:
                        annotation = str
                        converters[p.name] = input_record if p.name == "content" else input_records
                if p.name == "content":
                    annotation, converters[p.name] = str, input_record
                required = default is inspect.Parameter.empty
                default = ... if required else default
                flag = "--" + p.name.replace("_", "-")
                if p.kind == inspect.Parameter.KEYWORD_ONLY:
                    # Keep existing positive-only boolean flags.
                    info = typer.Option(default, flag)
                else:
                    info = typer.Argument(default)
                params.append(
                    inspect.Parameter(
                        p.name, inspect.Parameter.KEYWORD_ONLY, annotation=annotation, default=info
                    )
                )
            if cmd.name not in LOCAL_COMMANDS:
                params.append(
                    inspect.Parameter(
                        "max_bytes",
                        inspect.Parameter.KEYWORD_ONLY,
                        annotation=int | None,
                        default=typer.Option(None, "--max-bytes"),
                    )
                )
                if cmd.name != "template":
                    params.append(
                        inspect.Parameter(
                            "json",
                            inspect.Parameter.KEYWORD_ONLY,
                            annotation=bool | None,
                            default=typer.Option(None, "--json"),
                        )
                    )
                if cmd.name == "check":
                    params.append(
                        inspect.Parameter(
                            "fix",
                            inspect.Parameter.KEYWORD_ONLY,
                            annotation=str | None,
                            default=typer.Option(None, "--fix"),
                        )
                    )
            cast(Any, callback).__signature__ = inspect.Signature(params)
            if cmd.name in parents:
                groups[cmd.name].callback(invoke_without_command=True)(callback)
            elif " " in cmd.name:
                group, name = cmd.name.split(" ", 1)
                groups[group].command(name, help=cmd.description)(callback)
            else:
                app.command(cmd.name, help=cmd.description)(callback)

        for cmd in commands.values():
            attach(cmd)
        argv = list(sys.argv[1:] if args is None else args)
        # Preserve the legacy '--types a b' form alongside Typer's repeated options.
        start = 0
        while start < len(argv) and argv[start].startswith("--"):
            start += 1 if argv[start] in {"--json", "--version", "--help"} else 2
        selected = next(
            (
                cmd
                for cmd in sorted(
                    commands.values(), key=lambda c: len(c.name.split()), reverse=True
                )
                if argv[start : start + len(cmd.name.split())] == cmd.name.split()
            ),
            None,
        )
        if selected:
            list_flags = {
                "--" + p.name.replace("_", "-")
                for p in _parameters(selected)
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
        try:
            app(argv, standalone_mode=False, prog_name="unibrain")
        except typer.Exit as exc:
            raise SystemExit(exc.exit_code) from None
        except Exception as exc:
            # Click may be vendored by Typer; do not depend on its private exception classes.
            if hasattr(exc, "format_message"):
                raise ArgumentError(exc.format_message()) from None
            raise
        if "--help" in argv or "--version" in argv:
            raise SystemExit(0)
        return argparse.Namespace(**values)
