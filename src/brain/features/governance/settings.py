"""Commands for the constitution, roles, delegation and settings."""

from collections import Counter
from typing import Literal

from brain.agency import configuration, policy, presets
from brain.agency import dial as dial_settings
from brain.app.command import command
from brain.app.session import Session
from brain.features.common import handlers
from brain.kernel.envelope import Envelope, failure, response
from brain.kernel.io.lock import vault_lock
from brain.kernel.notes.catalog import (
    Catalog,
)
from brain.kernel.types import OPERATIONS
from brain.onboarding.setup import client_plans as client_proposals
from brain.orchestration import views
from brain.write import queue

command(
    "configuration propose",
    "Propose a batch of validated settings for chat review.",
    "configuration propose @choices.json --reason 'Settings chosen in chat'",
)(handlers.configuration_propose)
command("constitution show", "Show the vault constitution.", "constitution show")(
    handlers.constitution_show
)


@command("permissions presets", "Show the Careful, Balanced and Hands-off presets.")
def permission_presets(session: Session) -> Envelope:
    return response(presets.describe(session.root))


@command(
    "permissions preset",
    "Propose switching to a permission preset for chat review.",
    "permissions preset balanced --reason 'Chosen in chat'",
)
def permission_preset(
    session: Session, name: Literal["careful", "balanced", "hands_off"], *, reason: str
) -> Envelope:
    with vault_lock(session.root, by=session.actor):
        if presets.current(session.root) == name:
            return failure(
                "unchanged", "The vault already uses this preset.", "Choose another preset."
            )
        files = presets.changes(session.root, name)
        return handlers.propose_settings(session, files, reason=reason)


@command("roles", "List available roles and permissions.", "roles")
def roles(session: Session) -> Envelope:
    configured = policy.roles(session.root, Catalog.scan(session.root))
    return response(
        {
            name: available
            for name, role in configured.items()
            if (available := policy.visible_role(role, None))
        }
    )


@command("delegation show", "Show configured delegation levels.", "delegation show")
def delegation_show(session: Session) -> Envelope:
    threshold, areas = policy.delegation(session.root)
    return response({"promotion_after": threshold, "areas": areas})


@command("delegation suggest", "Suggest delegation changes for review.", "delegation suggest")
def delegation_suggest(session: Session) -> Envelope:
    threshold, areas = policy.delegation(session.root)
    accepted: Counter[tuple[str, str]] = Counter()
    for proposal in queue.list_proposals(session.root, queue.ProposalStatus.APPLIED):
        if proposal.by.startswith("ai:") and proposal.change_id:
            accepted.update(
                (area, proposal.details.get("operation", proposal.op))
                for area in proposal.details.get("areas", [])
            )
    suggestions = []
    for (area, op), count in sorted(accepted.items()):
        level = policy.level_for(areas, area, op)
        if count >= threshold and level is not None and level < 6:
            suggestions.append(
                {
                    "area": area,
                    "operation": op,
                    "accepted_unedited": count,
                    "level": level,
                    "suggested_level": level + 1,
                }
            )
    return response({"promotion_after": threshold, "suggestions": suggestions})


@command("dial show", "Show the focus/explore and critic settings.", "dial show")
def dial_show(session: Session) -> Envelope:
    """The owner's dial: focus or explore, critic strength, when to disagree."""
    return response(dial_settings.load(session.root).as_dict())


@command(
    "dial set",
    "Change the focus/explore and critic settings (AI requests wait for user confirmation).",
    "dial set --mode explore --critic brutal",
)
def dial_set(
    session: Session,
    *,
    mode: Literal["focus", "balanced", "explore"] | None = None,
    critic: Literal["gentle", "blunt", "brutal"] | None = None,
    disagree: Literal["always", "important", "asked"] | None = None,
) -> Envelope:
    """Change the dial locally, or propose it when called by AI."""
    if not session.owner:
        patch = {
            key: value
            for key, value in (("mode", mode), ("critic", critic), ("disagree", disagree))
            if value is not None
        }
        return handlers.configuration_propose(
            session, {"dial": patch}, reason="Change assistant dial settings"
        )
    current = dial_settings.load(session.root)
    updated = dial_settings.Dial(
        mode or current.mode, critic or current.critic, disagree or current.disagree
    )
    dial_settings.save(session.root, updated)
    return response(updated.as_dict())


@command(
    "configuration options",
    "List valid configuration choices, effects and current stored settings.",
    "configuration options",
)
def configuration_options(session: Session) -> Envelope:
    """Describe supported configuration choices without proposing or changing anything."""
    return response(
        {
            "settings": configuration.SPECS,
            "current": {name: policy.settings(session.root, name) for name in configuration.PATHS},
            "delegation": {
                "levels": [1, 2, 3, 4, 5, 6],
                "operations": [*OPERATIONS, "*"],
                "promotion_after": "Positive integer",
            },
            "permissions": {
                "version": 1,
                "chat_types": "Explicit ordinary record types; default []",
                "expires_minutes": "1 to 1440; default 30",
                "grants": "Explicit client, operations, types, paths, expiry, max_uses, max_files; "
                "kind standing/session/task. Session and task scopes require their context IDs.",
            },
        }
    )


@command(
    "clients propose",
    "Propose a detected client connection for chat review.",
    "clients propose codex",
)
def clients_propose(session: Session, client: str) -> Envelope:
    """Prepare an exact local MCP connection addition for chat review."""
    with vault_lock(session.root, by=session.actor):
        item = client_proposals.plan(session.root, client)
        proposed = queue.propose(
            session.root,
            op="client_setup",
            by=session.actor,
            files=[item],
            note_id=None,
            details={},
            summary=f"Connect {client} to UniBrain",
            context=session.current(),
        )
    return response({"proposal_id": proposed.id, "review": proposed.review, "applied": False})


@command(
    "view export",
    "Create or preview a local sharing card (owner).",
    'view export "Portfolio" --format json',
    requires_confirmation=True,
)
def view_export(
    session: Session, ref: str, *, format: Literal["md", "json"] = "md", preview: bool = False
) -> Envelope:
    data, change = views.export(
        session.index,
        session.registry,
        ref,
        format=format,
        access=session.access,
        preview=preview,
        by=session.actor,
        consent=session.current().consent,
    )
    return response(data, change_id=change)


@command(
    "view revoke",
    "Remove a generated local card (owner).",
    "view revoke EXPORT_ID",
    requires_confirmation=True,
)
def view_revoke(session: Session, export_id: str) -> Envelope:
    data, change = views.revoke(
        session.root, export_id, by=session.actor, consent=session.current().consent
    )
    return response(data, change_id=change)
