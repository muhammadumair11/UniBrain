"""The policy gateway: every write decides here whether it applies, waits, or is refused.

The decision comes from the note type's policy for the operation:

* **apply**: written and logged at once (most memory-layer changes);
* **review**: becomes a proposal in the review queue (model-layer changes, deletes, secrets);
* **owner_only**: refused for anyone but the owner (agency-layer notes: constitution, roles,
  views). Constitution and role create/edits instead wait for owner review.

The owner's seat (types marked `seat: true`) is stricter still: an AI's write to it never
applies, whatever the type policy, role or delegation level. It waits for the owner's approval,
or is refused for unsupported agency-layer types.

Owner writes can apply directly, subject to owner-scoped constitution rules. AI clients
combine the type policy with the active role and area delegation.
"""

from __future__ import annotations

import datetime as dt
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from brain.agency import grants, permissions, policy, settings
from brain.core.lock import vault_lock
from brain.core.note import Note
from brain.core.types import Layer, PolicyAction, Registry, TypeDef
from brain.history.changelog import Change, FileChange, apply_changes
from brain.index.store import fast_catalog
from brain.interfaces.registry import load_registry
from brain.read.purpose import denied
from brain.self import safeguards
from brain.write.queue import OWNER, Proposal, propose


class PolicyRefusal(PermissionError):
    """The operation is owner-only for this type."""


@dataclass
class Submission:
    change: Change | None = None
    proposal: Proposal | None = None


# Existing typed handlers can render validated changes without committing them.
# Only the operation planner establishes this context; it never changes authority.
PREVIEW: ContextVar[list[dict[str, Any]] | None] = ContextVar("write_preview", default=None)


# Operations judged like another one: a rename changes the note's title and file name.
POLICY_ALIASES = policy.ALIASES


# Model-layer types an AI may still only propose under field autonomy (queue only).
QUEUE_ONLY = frozenset({"pattern"})


def decide(
    typedef: TypeDef, op: str, by: str, *, autonomy: str = "review", privacy: str = "open"
) -> PolicyAction:
    if by == OWNER or by.startswith("import:"):
        return PolicyAction.APPLY
    operation = POLICY_ALIASES.get(op, op)
    configured = typedef.policy.get(operation, PolicyAction.REVIEW)
    if typedef.layer is Layer.AGENCY:
        return (
            PolicyAction.REVIEW
            if typedef.name in {"constitution", "role"} and operation != "delete"
            else PolicyAction.OWNER_ONLY
        )
    if configured is PolicyAction.OWNER_ONLY:
        return PolicyAction.OWNER_ONLY
    if typedef.seat:
        return PolicyAction.REVIEW
    if privacy == "strict" and typedef.name == "person":
        return PolicyAction.REVIEW  # people's data waits for the owner
    if autonomy == "field":
        # the field is the AI's to work in; only critical changes wait.
        if operation == "delete" or typedef.name in QUEUE_ONLY:
            return PolicyAction.REVIEW
        return PolicyAction.APPLY
    if configured is PolicyAction.APPLY and typedef.layer is Layer.MODEL:
        return PolicyAction.REVIEW
    return configured


def assess(
    root: Path,
    *,
    op: str,
    by: str,
    files: list[FileChange],
    details: dict[str, Any],
    typedef: TypeDef | None = None,
    registry: Registry | None = None,
) -> tuple[bool, int | None, set[str]]:
    if (root / "_brain/types").is_dir():
        registry = load_registry(root)
        if typedef is not None:
            typedef = registry.types.get(typedef.name)
    validation_registry = registry
    catalog = fast_catalog(root, registry)
    ai = by.startswith("ai:")
    role = details.get("role") if ai else None
    operation = POLICY_ALIASES.get(op, op)
    role_config = policy.selected_role(root, catalog, role) if role else {}
    if role and operation not in role_config["allowed_ops"]:
        raise policy.PolicyError(f"Role {role!r} does not allow {operation}.")
    type_registry = registry
    areas: set[str] = set()
    review = False
    review_reasons: set[str] = set()
    clauses = policy.constitution_rules(root, catalog)
    for change in files:
        before = Note.parse(change.before or "").fields()
        after = Note.parse(change.after or "").fields()
        if after.get("type") and change.path.endswith(".md"):
            from brain.core.validate import errors, validate

            validation_registry = validation_registry or load_registry(root)
            if after["type"] not in validation_registry.types:
                raise policy.PolicyError(
                    "A record type changed or disappeared; prepare a fresh change."
                )
            previous = {
                (i.code, i.field, i.message) for i in errors(validate(before, validation_registry))
            }
            introduced = [
                i
                for i in errors(validate(after, validation_registry))
                if (i.code, i.field, i.message) not in previous
            ]
            if introduced:
                raise policy.PolicyError(
                    "The change no longer matches its record schema; prepare it again."
                )
        scope = policy.area_keys(root, catalog, before, change.path)
        scope.update(policy.area_keys(root, catalog, after, change.path))
        areas.update(scope)
        fields = after or before
        policy.check_red_lines(
            clauses, op, fields, scope, "ai" if ai else "owner", details.get("field")
        )
        if op != operation:
            policy.check_red_lines(
                clauses,
                operation,
                fields,
                scope,
                "ai" if ai else "owner",
                details.get("field"),
            )
        if not ai:
            if typedef is not None and after.get("type") == typedef.name:
                safeguards.validate_change(
                    root,
                    catalog,
                    change.path,
                    before,
                    after,
                    layer=typedef.layer,
                    ai=False,
                    on=dt.date.today(),
                )
            continue
        name = fields.get("type")
        current = typedef if typedef is not None and name == typedef.name else None
        if current is None and isinstance(name, str):
            type_registry = type_registry or load_registry(root)
            current = type_registry.types.get(name)
        if current is None:
            if op == "rename":
                raise policy.PolicyError("An AI rename would also edit an untyped note.")
            continue
        if op == "rename" and (
            fields.get("sensitivity", current.sensitivity_default.value)
            in ("confidential", "secret")
            or denied(fields.get("use_limits"), None)
        ):
            raise policy.PolicyError("An AI rename would also edit a restricted record.")
        action = decide(
            current, op, by, autonomy=settings.autonomy(root), privacy=settings.privacy(root)
        )
        if action is PolicyAction.OWNER_ONLY:
            raise policy.PolicyError(f"'{current.name}' notes are changed only by the owner.")
        review |= safeguards.validate_change(
            root,
            catalog,
            change.path,
            before,
            after,
            layer=current.layer,
            ai=True,
            on=dt.date.today(),
            review_reasons=review_reasons,
        )
        if current.name == "area" and (op == "rename" or details.get("field") == "title"):
            raise policy.PolicyError(
                "Area names used by delegation can only be changed by the owner."
            )
        review |= action is PolicyAction.REVIEW
        if before and after and before.get("sensitivity") != after.get("sensitivity"):
            review = True
        if current.name == "claim" and before.get("contradicts") != after.get("contradicts"):
            review = True
        if role == "critic":
            targets = policy.related(catalog, after, change.path, "challenges")
            if (
                current.name != "claim"
                or after.get("stance") != "against"
                or not targets
                or any(not policy.public_claim(root, catalog, path) for path in targets)
            ):
                raise policy.PolicyError(
                    "The critic must create an against claim linked to a"
                    " readable claim by challenges."
                )
    if not ai:
        return review, None, areas
    _, levels = policy.delegation(root)
    configured_levels = [policy.level_for(levels, area, operation) for area in areas or {"*"}]
    configured = [level for level in configured_levels if level is not None]
    if "delegation_level" in role_config:
        for area in areas or {"*"}:
            cap = policy.level_for(role_config["delegation"], area, operation)
            configured.append(cap if cap is not None else role_config["delegation_level"])
    level = min(configured) if configured else None
    if level is not None and level <= 2:
        instruction = "can only inform" if level == 1 else "can recommend changes in chat"
        raise policy.PolicyError(f"Delegation level {level} {instruction}.")
    if review_reasons:
        details["review_reasons"] = sorted(review_reasons)
    return review or level in {3, 4}, level, areas


def submit(
    root: Path,
    typedef: TypeDef,
    *,
    registry: Registry | None = None,
    op: str,
    by: str,
    files: list[FileChange],
    note_id: str | None,
    details: dict[str, Any],
    summary: str,
    now: dt.datetime | None = None,
    force_review: bool = False,
) -> Submission:
    with vault_lock(root, by=by):
        if role := policy.ROLE.get():
            details = {**details, "role": role}
        try:
            review, level, areas = assess(
                root,
                op=op,
                by=by,
                files=files,
                details=details,
                typedef=typedef,
                registry=registry,
            )
        except policy.PolicyError as exc:
            raise PolicyRefusal(str(exc)) from exc
        if by.startswith("ai:"):
            details = {**details, "areas": sorted(areas), "operation": POLICY_ALIASES.get(op, op)}
        runtime = permissions.RUNTIME.get() or {}
        for key in ("operation_id", "action_id", "purpose", "method_digest"):
            if runtime.get(key) is not None:
                details = {**details, key: runtime[key]}
        if level is not None:
            details["delegation_level"] = level
        if by.startswith("ai:") and (runtime.get("draft") or runtime.get("paused")):
            force_review = True
        if review and not force_review and by.startswith("ai:"):
            grant = grants.match(root, op, by, files, details)
            if grant is not None:
                review = False
                details = {
                    **details,
                    "permission_grant": grant["id"],
                    "approval_channel": "owner-delegated-scope",
                }
        preview = PREVIEW.get()
        if preview is not None:
            mode = "automatic"
            if review or force_review:
                mode = permissions.prepare(root, op, files, details, dt.datetime.now(dt.UTC))[
                    "mode"
                ]
            preview.append(
                {
                    "op": op,
                    "files": files,
                    "details": details,
                    "summary": summary,
                    "note_id": note_id,
                    "mode": mode,
                    "type": typedef.name,
                    "force_review": force_review,
                }
            )
            return Submission(
                proposal=Proposal(
                    id="preview",
                    created=dt.datetime.now(dt.UTC).isoformat(),
                    by=by,
                    op=op,
                    note_id=note_id,
                    files=files,
                    details=details,
                    summary=summary,
                )
            )
        if review or force_review:
            return Submission(
                proposal=propose(
                    root,
                    op=op,
                    by=by,
                    files=files,
                    note_id=note_id,
                    details=details,
                    summary=summary,
                    now=now,
                )
            )
        return Submission(
            change=apply_changes(
                root, op=op, by=by, files=files, note_id=note_id, details=details, now=now
            )
        )
