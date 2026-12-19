"""Plain-language views of the rules: which exist, how types route now, which fired for a change."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from brain.agency import permissions, policy
from brain.agency.operation_store import load as load_operation
from brain.agency.rules.chain import check, rules
from brain.agency.rules.routing import decide
from brain.index.store import Index
from brain.kernel import settings
from brain.kernel.types import OPERATIONS
from brain.kernel.types.resolve import load_registry


def type_routing(root: Path, actor: str = "ai:client") -> dict[str, Any]:
    """How each record type routes an AI write under the vault's current settings."""
    autonomy, privacy = settings.autonomy(root), settings.privacy(root)
    registry = load_registry(root)
    return {
        "autonomy": autonomy,
        "privacy": privacy,
        "note": "Before roles, delegation, red lines, safeguards and grants.",
        "types": {
            name: {
                op: decide(typedef, op, actor, autonomy=autonomy, privacy=privacy).value
                for op in OPERATIONS
            }
            for name, typedef in sorted(registry.types.items())
        },
    }


def matrix(root: Path) -> dict[str, Any]:
    return {"rules": rules(), "type_routing": type_routing(root)}


def fired(index: Index, proposal: Any) -> dict[str, Any]:
    """Re-run the rules on a proposal's exact changes and name the ones that decided."""
    details = dict(proposal.details)
    try:
        verdict = check(
            index, op=proposal.op, by=proposal.by, files=proposal.files, details=details
        )
    except policy.PolicyError as exc:
        return {"refused": str(exc), "note": "The current rules would refuse these changes."}
    except (OSError, ValueError) as exc:
        return {"unavailable": f"The rules could not be evaluated: {exc}"}
    return {
        "rules_require_review": verdict.review,
        "note": "A proposal waits for a chat decision even when no rule requires it: "
        "settings, undo, draft sessions and some commands always ask.",
        "delegation_level": verdict.level,
        "decisions": [
            {"rule": d.rule, "action": d.action, "reason": d.reason}
            for d in verdict.decisions
            if d.action != "apply" or d.rule != "type-policy"
        ],
    }


def route(index: Index, proposal: Any) -> dict[str, Any]:
    """Explain how a proposal will be decided: in chat, or not at all, and which rules fired."""
    root = index.root
    route = proposal.details.get("approval_route")
    if not route:
        return {
            "proposal_id": proposal.id,
            "status": proposal.status.value,
            "mode": "deny",
            "reason": permissions.LEGACY,
            "next_action": "review renew",
        }
    current, reason = permissions.chat_eligible(root, proposal.op, proposal.files, proposal.details)
    chat = current
    expired = chat and dt.datetime.now(dt.UTC) >= dt.datetime.fromisoformat(route["expires_at"])
    next_action = "review renew" if expired else "review confirm"
    if proposal.details.get("operation_id"):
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
        "mode": "chat",
        "reason": reason,
        "digest": permissions.digest(proposal.files),
        "expires_at": route.get("expires_at"),
        "next_action": next_action,
        "expired": expired,
        "confirmation_trust": "client-attested",
        "rules": fired(index, proposal),
    }
