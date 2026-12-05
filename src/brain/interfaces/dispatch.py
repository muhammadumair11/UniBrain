"""One command contract for both transports."""

import inspect
import sqlite3
from dataclasses import replace
from types import UnionType
from typing import Any, Literal, get_args, get_origin, get_type_hints

from jsonschema import Draft202012Validator

from brain import telemetry
from brain.agency import consent, permissions, policy
from brain.core.lock import LockBusyError, vault_lock
from brain.core.types import TypeRegistryError
from brain.history.changelog import ConflictError
from brain.index import store as index_store
from brain.index.rulebook import RulebookError
from brain.index.store import IndexUnavailableError
from brain.interfaces.commands import COMMANDS, Command, Session
from brain.interfaces.response import (
    DEFAULT_BYTES,
    MAX_BYTES,
    Envelope,
    bounded,
    encode,
    failure,
    message,
)
from brain.onboarding import gate
from brain.read.reader import read_note
from brain.read.visibility import Access
from brain.secrets.store import SecretStoreError
from brain.write.queue import ReviewError

EDIT_COMMANDS = frozenset(
    {"append", "update_field", "update_section", "link", "rename", "resolve", "revisit"}
)
GARDEN_WRITES = EDIT_COMMANDS | {"write", "capture"}
CONFIDENTIAL_READS = frozenset(
    {
        "find",
        "read",
        "context",
        "application fit",
        "help_candidates",
        "why",
        "calibration",
        "review_due",
        "contradictions",
        "drift",
        "forget review",
        "alignment",
        "authorship",
        "due",
    }
)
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


def dispatch(session: Session, name: str, arguments: dict[str, Any]) -> Envelope:
    """Run one command for one session; one span per command when tracing is on."""
    with telemetry.command_span(name if name in COMMANDS else "unknown", session.actor) as span:
        with index_store.command_scope():
            result = _dispatch(session, name, arguments)
        if telemetry.enabled():
            span["ok"] = result["ok"]
            span["error_codes"] = [error["code"] for error in result["errors"]]
            span["response_bytes"] = len(encode(result))
    return result


def _dispatch(session: Session, name: str, arguments: dict[str, Any]) -> Envelope:
    command = COMMANDS.get(name)
    if command is None or (command.private_input and not session.owner):
        return failure(
            "unknown-command", "This command is unavailable.", "List available commands."
        )
    if blocked := gate.check(session.root, name):
        return blocked
    schema = input_schema(command)
    validator = Draft202012Validator(schema)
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
    max_bytes = int(args.pop("max_bytes", DEFAULT_BYTES))
    if name == "session_start":
        session._types = None
    try:
        consequential = command.requires_confirmation or (
            name == "commit"
            and (
                args.get("init")
                or policy.settings(session.root, "history").get("allow_ai_commit") is not True
            )
        )
        if consequential and not session.owner and not consent.allowed(session.actor):
            from brain.interfaces.chat_actions import prepare
            from brain.interfaces.response import response

            return bounded(response(prepare(session, name, args)), max_bytes)
        token = policy.ROLE.set(session.role if not session.owner else None)
        permission_token = permissions.RUNTIME.set(
            {
                **(permissions.RUNTIME.get() or {}),
                "session_id": session.permission_session if session.persistent else None,
                "task_id": session.permission_task,
                "draft": session.permission_draft,
                "paused": session.permission_paused,
                "purpose": session.permission_purpose
                or (permissions.RUNTIME.get() or {}).get("purpose"),
            }
        )
        try:
            if session.persistent and session.role == "gardener" and name in GARDEN_WRITES:
                result = _run_garden_write(session, command, args)
            else:
                result = _run(session, command, args)
        finally:
            policy.ROLE.reset(token)
            permissions.RUNTIME.reset(permission_token)
    except policy.PolicyError as exc:
        result = failure("policy", str(exc), "Check the vault policy or ask its owner.")
    except (TypeRegistryError, RulebookError) as exc:
        code = "type-registry" if isinstance(exc, TypeRegistryError) else "rulebook"
        result = failure(code, str(exc), "Correct the indicated definitions in the vault.")
    except LockBusyError as exc:
        result = failure("busy", str(exc), "Wait for the current write and retry.")
    except ConflictError as exc:
        result = failure("conflict", str(exc), "Read the latest state and retry.")
    except ReviewError as exc:
        result = failure("review", str(exc), "Run review list to check the current status.")
    except SecretStoreError as exc:
        result = failure(
            "secret-store", str(exc), "Check the vault and run unibrain secret --help."
        )
    except KeyError:
        result = failure(
            "not-found",
            "The requested entry does not exist.",
            "Check the reference or change ID and retry.",
        )
    except ValueError:
        result = failure(
            "bad-value",
            "The command could not interpret an input or vault value.",
            "Check argument formats and run unibrain check if the problem persists.",
        )
    except (OSError, sqlite3.Error, IndexUnavailableError) as exc:
        detail = str(exc) if session.owner else "The vault operation could not be completed."
        result = failure("vault-io", detail, "Check vault access and try again.")
    if (
        session.persistent
        and not session.started
        and name
        not in {
            "session_start",
            "session_end",
            "doctor",
        }
    ):
        result["warnings"].append(
            message(
                "session-not-started",
                "The session has not started.",
                "Call session_start for vault context.",
            )
        )
    if name == "secret request" and result["ok"] and len(encode(result)) > max_bytes:
        return failure(
            "secret-response-limit",
            "The complete value exceeds the response limit.",
            "Increase max_bytes and request a new approval.",
        )
    return bounded(result, max_bytes)


def _run_garden_write(session: Session, command: Command, args: dict[str, Any]) -> Envelope:
    """Charge writes and proposals against an active gardener plan."""
    if command.name == "rename":
        return failure(
            "garden-rename",
            "Renaming can update multiple linked notes.",
            "Leave the suggested rename in the garden report for review.",
        )
    cost = len(args["records"]) if command.name == "capture" else 1
    with vault_lock(session.root, by=session.actor):
        remaining = session.garden_remaining
        if remaining is None or remaining < cost:
            return failure(
                "garden-budget",
                "This write exceeds the remaining garden budget.",
                "Run garden plan before writing, or report the remaining work for another run.",
            )
        result = _run(session, command, args)
        proposal = (result["data"] or {}).get("proposal_id") if result["ok"] else None
        change = result["change_id"]
        if result["ok"] and (change or proposal):
            session.garden_remaining = remaining - cost
            ids = ", ".join(
                f"{label} {identifier}"
                for label, identifier in (("change", change), ("proposal", proposal))
                if identifier
            )
            session.garden_receipts.append(f"- `{command.name}` ({cost}): {ids}")
        return result


def _run(session: Session, command: Command, args: dict[str, Any]) -> Envelope:
    if command.name in CONFIDENTIAL_READS:
        purpose = args.get("purpose")
        grant = session.confidential.active(purpose)
        if grant is not None:
            active = replace(session, access=Access(confidential=True, note_key=grant[1]))
            result = command.handler(active, **args)
            if session.confidential.active(purpose) != grant:
                return failure(
                    "confidential-locked",
                    "Confidential access ended during the read.",
                    "Request access again or repeat the read while locked.",
                )
            return result
    if session.owner or command.name not in EDIT_COMMANDS:
        return command.handler(session, **args)
    # The engine lock keeps the visibility check and the write in the same critical section.
    with vault_lock(session.root, by=session.actor):
        target = read_note(session.root, session.registry, args["ref"], purpose=args.get("purpose"))
        if not target.ok or target.withheld:
            return failure(
                "unavailable-note",
                "The note is unavailable for editing in this session.",
                "Check the note reference or ask the vault owner.",
            )
        if command.name == "link":
            linked = read_note(session.root, session.registry, args["target_ref"])
            if not linked.ok or (args["name"] == "contradicts" and linked.withheld):
                return failure(
                    "unavailable-note",
                    "The linked note could not be resolved.",
                    "Use the note ID or title from find.",
                )
        return command.handler(session, **args)
