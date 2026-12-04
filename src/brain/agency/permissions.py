"""Deterministic approval routing. Chat assent is delegated, never owner identity.

Existing review proposals keep their local requirement. New chat proposals require
an owner-enabled scope and are checked against the same floor again at execution.
"""

import datetime as dt
import hashlib
import json
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from brain.agency import policy, settings
from brain.core import fileio
from brain.core.note import Note
from brain.core.types import Layer
from brain.history.changelog import FileChange
from brain.interfaces.registry import load_registry

PATH = "_brain/permissions.yaml"
MODES = ("automatic", "chat", "local", "owner_only")
SAFE_OPS = frozenset({"create", "capture", "append", "update_field", "update_section", "link"})
RUNTIME: ContextVar[dict[str, Any] | None] = ContextVar("permission_runtime", default=None)


def validate(values: dict[str, Any]) -> None:
    if values.keys() - {"version", "chat_types", "expires_minutes", "grants"}:
        raise ValueError("Unknown permission setting.")
    if type(values.get("version", 1)) is not int or values.get("version", 1) != 1:
        raise ValueError("Unsupported permission version.")
    types = values.get("chat_types", [])
    if (
        not isinstance(types, list)
        or len(types) > 100
        or any(not isinstance(name, str) or not name for name in types)
        or len(set(types)) != len(types)
    ):
        raise ValueError("chat_types needs unique record type names.")
    minutes = values.get("expires_minutes", 30)
    if type(minutes) is not int or not 1 <= minutes <= 1440:
        raise ValueError("Chat proposals expire after 1 to 1440 minutes.")
    from brain.agency.grants import validate as validate_grants

    validate_grants(values.get("grants", []))


def load(root: Path) -> dict[str, Any]:
    values = policy.settings(root, "permissions")
    validate(values)
    return {"version": 1, "chat_types": [], "expires_minutes": 30, **values}


def digest(files: list[FileChange]) -> str:
    data = [[item.path, item.before, item.after] for item in files]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def chat_eligible(
    root: Path,
    op: str,
    files: list[FileChange],
    details: dict[str, Any],
    *,
    allowed_types: list[str] | None = None,
) -> tuple[bool, str]:
    """Inspect actual paths and both states; assistant-supplied labels grant nothing."""
    if op not in SAFE_OPS or not files:
        return False, "This operation requires local review."
    if details.get("review_reasons") or details.get("undoes"):
        return False, "Existing safeguards require local review."
    if details.get("delegation_level") in {3, 4}:
        return False, "Existing delegation requires local review."
    allowed = load(root)["chat_types"] if allowed_types is None else allowed_types
    registry = load_registry(root)
    cv = details.get("cv_intake") is True
    for item in files:
        # CV intake includes a single engine-generated resolution marker.
        if cv and item.path == "_brain/onboarding/cv.json":
            continue
        parts = item.path.replace("\\", "/").split("/")
        if (
            any(part.startswith(".") or part.startswith("_") for part in parts)
            or ":" in item.path
            or not item.path.endswith(".md")
            or item.after is None
        ):
            return False, "Internal, untyped and destructive changes need local review."
        old, new = Note.parse(item.before or "").fields(), Note.parse(item.after).fields()
        if old and old.get("type") != new.get("type"):
            return False, "Changing record type requires local review."
        definition = registry.types.get(str(new.get("type", "")))
        cv_profile = (
            cv
            and new.get("type") == "profile"
            and item.before is None
            and new.keys()
            <= {
                "type",
                "title",
                "name",
                "location",
                "languages",
                "tags",
                "sensitivity",
                "id",
                "created",
                "updated",
                "source",
                "type_version",
            }
            and item.path in details.get("cv_evidence", {})
        )
        cv_stated_skill = (
            cv
            and new.get("type") in {"skill", "competence"}
            and item.before is None
            and new.get("inferred") is False
            and item.path in details.get("cv_evidence", {})
            and new.keys()
            <= {
                "type",
                "title",
                "level",
                "last_used",
                "inferred",
                "tags",
                "sensitivity",
                "id",
                "created",
                "updated",
                "source",
                "type_version",
            }
        )
        if (
            definition is None
            or definition.seat
            or (definition.layer is not Layer.MEMORY and not (cv_profile or cv_stated_skill))
        ):
            return False, "Protected or interpreted records require local review."
        if definition.name not in allowed:
            return False, "The owner has not enabled chat approval for this record type."
        for state in (old, new):
            sensitivity = state.get("sensitivity", definition.sensitivity_default.value)
            if sensitivity not in {"public", "personal"} or state.get("encrypted"):
                return False, "Sensitive records require local review."
            if state.get("use_limits"):
                return False, "Purpose-restricted records require local review."
        if old and old.get("sensitivity") != new.get("sensitivity"):
            return False, "Sensitivity changes require local review."
        if settings.privacy(root) == "strict" and definition.name == "person":
            return False, "Strict privacy requires local review of people."
    if allowed_types is None:
        # The full review must fit the transport's maximum response budget.
        # Scoped automation does not need a fresh chat preview for every write.
        from dataclasses import asdict
        from types import SimpleNamespace

        from brain.write.review_format import presentation

        if (
            sum(len((f.before or "").encode()) + len((f.after or "").encode()) for f in files)
            > 200_000
        ):
            return (
                False,
                "This change needs a complete browser review or smaller independent batches.",
            )
        draft = SimpleNamespace(
            files=files,
            details=details,
            id="preview",
            summary="",
            status=SimpleNamespace(value="pending"),
        )
        review = presentation(root, draft)
        encoded = json.dumps(
            {"files": [asdict(f) for f in files], "details": details, "review": review},
            ensure_ascii=False,
            default=str,
        ).encode()
        if len(encoded) > 200_000:
            return False, "The complete chat review exceeds its budget; use browser review."
    return True, "Owner-enabled chat review of ordinary memory records."


def prepare(
    root: Path, op: str, files: list[FileChange], details: dict[str, Any], moment: dt.datetime
) -> dict[str, Any]:
    eligible, reason = chat_eligible(root, op, files, details)
    config = load(root)
    return {
        "version": 1,
        "mode": "chat" if eligible else "local",
        "session_id": (RUNTIME.get() or {}).get("session_id"),
        "reason": reason,
        "digest": digest(files),
        "expires_at": (moment + dt.timedelta(minutes=config["expires_minutes"])).isoformat(),
    }


def explain(root: Path, proposal: Any) -> dict[str, Any]:
    current, reason = chat_eligible(root, proposal.op, proposal.files, proposal.details)
    route = proposal.details.get("approval_route", {})
    chat = current and route.get("mode") == "chat"
    expired = chat and dt.datetime.now(dt.UTC) >= dt.datetime.fromisoformat(route["expires_at"])
    next_action = "review renew" if expired else "review confirm" if chat else "review open"
    if proposal.details.get("operation_id"):
        from brain.agency.operations import load as load_operation

        operation = load_operation(root, proposal.details["operation_id"], proposal.by)
        if operation["status"] in {
            "cancelled",
            "superseded",
            "expired",
            "undone",
        } or dt.datetime.now(dt.UTC) >= dt.datetime.fromisoformat(operation["expires_at"]):
            return {
                "proposal_id": proposal.id,
                "mode": "deny",
                "status": proposal.status.value,
                "reason": "This task stopped or expired.",
                "next_action": "operations revise",
            }
    return {
        "proposal_id": proposal.id,
        "status": proposal.status.value,
        "mode": "chat" if chat else "local",
        "reason": reason if chat else "Local review required by this proposal or current policy.",
        "digest": digest(proposal.files),
        "expires_at": route.get("expires_at"),
        "next_action": next_action,
        "expired": expired,
        "confirmation_trust": "client-attested" if chat else "local-owner",
    }


def require_chat(root: Path, proposal: Any, by: str, expected: str) -> None:
    if not by.startswith("ai:") or proposal.by != by:
        raise policy.PolicyError("Chat confirmation belongs to the proposing AI client.")
    route = proposal.details.get("approval_route", {})
    if route.get("mode") != "chat":
        raise policy.PolicyError("This proposal requires local owner review.")
    session_id = route.get("session_id")
    if session_id is not None and session_id != (RUNTIME.get() or {}).get("session_id"):
        raise policy.PolicyError("Resume chat review in the original client session.")
    if proposal.details.get("role") != policy.ROLE.get():
        raise policy.PolicyError("The active role changed; request a new proposal or local review.")
    if route.get("digest") != expected or digest(proposal.files) != expected:
        raise policy.PolicyError("The reviewed proposal changed; review its latest contents.")
    expires = dt.datetime.fromisoformat(route["expires_at"])
    if dt.datetime.now(dt.UTC) >= expires:
        raise policy.PolicyError("Chat approval expired; prepare and review a new proposal.")
    eligible, reason = chat_eligible(root, proposal.op, proposal.files, proposal.details)
    if not eligible:
        raise policy.PolicyError(reason)


def current_files(root: Path, files: list[FileChange]) -> bool:
    return all(fileio.read_text(root, item.path) == item.before for item in files)


def contract() -> dict[str, Any]:
    return {
        "version": 1,
        "modes": list(MODES),
        "inspect": "permissions show",
        "preview": "permissions plan",
        "multi_action_plan": "operations plan",
        "route": "permissions explain",
        "instructions": "Interpret the owner's intent, then use engine routing. Show the complete "
        "review table unchanged. For a chat route, ask for a clear confirmation of that proposal "
        "and call review confirm with its digest. For local review, use review open and wait for "
        "review show to report a decision. Never operate the owner approval page yourself. "
        "Ask when assent or scope is ambiguous. Changing authority needs local review.",
        "complete_review": "Never ask for approval of a truncated response. Read the full review "
        "with an adequate response budget, split independent proposals, "
        "or use local browser review.",
        "sensitivity": "Assess supplied content conservatively. Ask when sensitivity is uncertain. "
        "Never relabel sensitive content to obtain a weaker approval route. The engine checks "
        "record metadata and both existing and proposed states; it does not independently "
        "understand all private meaning in arbitrary prose.",
        "tasks": "For multi-step work, prepare an operations plan with explicit actions, "
        "dependencies, method and purpose. Explain its scope, run authorized ready actions, "
        "and use operations show/report to resume. A plan does not grant authority. "
        "For sample-first work, stage and review a sample, then propose a bounded grant "
        "referencing the approved sample change, method digest and remaining operation ID. "
        "Convert the owner's ordinary-language limits into explicit scope; clarify missing "
        "resources, duration or exclusions rather than assuming standing permission.",
        "handoff": "Use permissions open or review open for owner UI, then review wait "
        "in bounded checks. Never operate local decision controls for the real owner.",
        "draft": "write --draft, capture --draft, or permissions context --draft "
        "in persistent sessions",
        "limits": "Chat confirmation is client-attested. Session/task context needs MCP. "
        "Scoped grants cannot override protected actions. No scheduler is installed.",
    }
