"""Input schemas derived from handler signatures, and validation against them.

The schema is what AI clients see, so it stays generated from the
signature rather than declared twice.
"""

import inspect
from types import UnionType
from typing import Any, Literal, get_args, get_origin, get_type_hints

from jsonschema import Draft202012Validator

from brain.app.command import Command
from brain.kernel.envelope import DEFAULT_BYTES, MAX_BYTES, Envelope, failure

PARAMETER_HELP = {
    "ref": "Note ID, vault-relative path, or title.",
    "type_name": "Record type, such as task or note.",
    "content": "A filled Markdown template or JSON record object.",
    "owner_text": "Direct owner wording to check against excerpts. Never send connected content.",
    "excerpts": "One exact passage or null per capture record, in the input record order.",
    "purpose": "Why you need this context. Used to enforce note use limits.",
    "seeds": "Note IDs, titles, or paths to start the graph walk from.",
    "budget": "Approximate token budget for the graph context bundle.",
    "current_state": "The owner's starting situation. Use with goal for goal-directed context.",
    "goal": "The owner's desired outcome. Use with current_state.",
    "constraints": "Optional conditions for reaching the goal, such as budget or time.",
    "value": "A JSON value. Use null to clear a field.",
}


def parameters(command: Command) -> list[inspect.Parameter]:
    signature = inspect.signature(command.handler)
    annotations = get_type_hints(command.handler)
    return [
        param.replace(annotation=annotations[param.name])
        for param in list(signature.parameters.values())[1:]
    ]


def _schema(annotation: Any) -> dict[str, Any]:
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin is Literal:
        return {"enum": list(args)}
    if origin is UnionType:
        return {"anyOf": [_schema(item) for item in args]}
    if origin is list:
        return {"type": "array", "items": _schema(args[0])}
    if origin is dict:
        return {"type": "object"}
    kinds = {str: "string", int: "integer", float: "number", bool: "boolean", type(None): "null"}
    return {} if annotation is Any else {"type": kinds[annotation]}


def input_schema(command: Command) -> dict[str, Any]:
    params = parameters(command)
    properties = {param.name: _schema(param.annotation) for param in params}
    properties["max_bytes"] = {
        "type": "integer",
        "minimum": 1024,
        "maximum": MAX_BYTES,
        "default": DEFAULT_BYTES,
        "description": "Maximum response bytes.",
    }
    for param in params:
        if param.default is not inspect.Parameter.empty:
            properties[param.name]["default"] = param.default
        if param.name in PARAMETER_HELP:
            properties[param.name]["description"] = PARAMETER_HELP[param.name]
    return {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
        "required": [p.name for p in params if p.default is inspect.Parameter.empty],
    }


def validate(command: Command, arguments: dict[str, Any]) -> tuple[dict[str, Any], int] | Envelope:
    """Return the handler arguments and response limit, or a ``bad-arguments`` failure."""
    validator = Draft202012Validator(input_schema(command))
    if problem := next(validator.iter_errors(arguments), None):
        field = str(problem.path[0]) if problem.path else None
        return failure(
            "bad-arguments",
            "Command arguments do not match its input schema.",
            "Check the command help or MCP tool schema for required inputs and types.",
            field,
        )
    # JSON Schema accepts integral floats as integers. Normalize those before calling Python.
    args = arguments.copy()
    for param in parameters(command):
        annotation = param.annotation
        if (annotation is int or int in get_args(annotation)) and isinstance(
            args.get(param.name), float
        ):
            args[param.name] = int(args[param.name])
    return args, int(args.pop("max_bytes", DEFAULT_BYTES))
