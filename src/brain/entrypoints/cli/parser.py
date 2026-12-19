"""Typer app generated from the command registry: one declaration serves help and parsing."""

import argparse
import inspect
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, cast, get_args, get_origin

import typer

from brain.app import registry
from brain.app.command import Command
from brain.entrypoints.cli.argv import normalize, parameters
from brain.entrypoints.cli.inputs import input_record, input_records
from brain.interfaces import declarations  # noqa: F401 - registers the local commands
from brain.interfaces.interaction import ArgumentError
from brain.version import __version__


def _global_options(values: dict[str, Any]) -> Callable[..., None]:
    """The callback that reads the options accepted before any command."""

    def global_options(  # noqa: PLR0913 - each parameter is a global CLI option
        ctx: typer.Context,
        vault: Path | None = None,
        client: str | None = None,
        acting_role: str | None = None,
        session: str | None = None,
        json: bool = False,
        max_bytes: int | None = None,
        version: bool = False,
    ) -> None:
        if version:
            typer.echo(f"unibrain {__version__}")
            raise typer.Exit()
        values.update(
            vault=vault, client=client, acting_role=acting_role, session=session, json=json
        )
        if max_bytes is not None:
            values["max_bytes"] = max_bytes

    return global_options


def _choice_converter(choices: tuple[Any, ...]) -> Callable[[str], str]:
    def choice(value: str, options: tuple[Any, ...] = choices) -> str:
        if value not in options:
            raise ArgumentError(f"Choose one of: {', '.join(map(str, options))}")
        return value

    return choice


def _annotation(
    cmd: Command, p: inspect.Parameter, converters: dict[str, Callable[[Any], Any]]
) -> Any:
    """The type Typer parses for a command parameter; records any converter it needs."""
    annotation = p.annotation
    choices = get_args(annotation) if get_origin(annotation) is Literal else ()
    if choices:
        annotation, converters[p.name] = str, _choice_converter(choices)
    elif annotation is Any:
        annotation, converters[p.name] = str, json.loads
    elif get_origin(annotation) in {dict, list} or any(
        get_origin(t) in {dict, list} for t in get_args(annotation)
    ):
        if (annotation == list[str] or list[str] in get_args(annotation)) and not (
            # Excerpts may hold any text, so imports take them as one JSON array.
            cmd.name in {"onboarding_cv", "onboarding_import"} and p.name == "excerpts"
        ):
            annotation = list[str]
        else:
            annotation = str
            converters[p.name] = input_record if p.name == "content" else input_records
    if p.name == "content":
        annotation, converters[p.name] = str, input_record
    return annotation


def _typer_parameter(
    cmd: Command, p: inspect.Parameter, converters: dict[str, Callable[[Any], Any]]
) -> inspect.Parameter:
    annotation, default = _annotation(cmd, p, converters), p.default
    required = default is inspect.Parameter.empty
    default = ... if required else default
    flag = "--" + p.name.replace("_", "-")
    if p.kind == inspect.Parameter.KEYWORD_ONLY:
        # Keep existing positive-only boolean flags.
        info = typer.Option(default, flag)
    else:
        info = typer.Argument(default)
    return inspect.Parameter(
        p.name, inspect.Parameter.KEYWORD_ONLY, annotation=annotation, default=info
    )


def _engine_options(cmd: Command) -> list[inspect.Parameter]:
    """Options every engine command accepts besides its own parameters."""
    params = [
        inspect.Parameter(
            "max_bytes",
            inspect.Parameter.KEYWORD_ONLY,
            annotation=int | None,
            default=typer.Option(None, "--max-bytes"),
        )
    ]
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
    return params


def _attach(
    app: typer.Typer,
    groups: dict[str, typer.Typer],
    parents: set[str],
    values: dict[str, Any],
    cmd: Command,
) -> None:
    """Register one command on the app; its callback stores the parsed values."""
    converters: dict[str, Callable[[Any], Any]] = {}

    def callback(**kwargs: Any) -> None:
        ctx = kwargs.pop("ctx")
        if ctx.invoked_subcommand:
            return
        values["_command"] = cmd.name
        for key, value in kwargs.items():
            if value is not None or (cmd.local and key != "ctx"):
                values[key] = converters.get(key, lambda x: x)(value)

    params = [
        inspect.Parameter("ctx", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=typer.Context)
    ]
    params.extend(_typer_parameter(cmd, p, converters) for p in parameters(cmd))
    if not cmd.local:
        params.extend(_engine_options(cmd))
    cast(Any, callback).__signature__ = inspect.Signature(params)
    if cmd.name in parents:
        groups[cmd.name].callback(invoke_without_command=True)(callback)
    elif " " in cmd.name:
        group, name = cmd.name.split(" ", 1)
        groups[group].command(name, help=cmd.description)(callback)
    else:
        app.command(cmd.name, help=cmd.description)(callback)


class Parser:
    """Compatibility facade for callers; all actual parsing is performed by Typer."""

    def parse_args(self, args: list[str] | None = None) -> argparse.Namespace:
        values: dict[str, Any] = {
            "_command": "onboarding",
            "vault": None,
            "client": None,
            "acting_role": None,
            "session": None,
            "json": False,
        }
        app = typer.Typer(add_completion=False, pretty_exceptions_enable=False)
        app.callback(invoke_without_command=True)(_global_options(values))
        commands = {**registry.engine_commands(), **registry.local_commands()}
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

        for cmd in commands.values():
            _attach(app, groups, parents, values, cmd)
        argv = normalize(list(sys.argv[1:] if args is None else args), commands)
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
