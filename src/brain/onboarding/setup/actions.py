"""Chat approval for the setup steps that change files: prepare a packet, then decide on it.

Packets use the same format and checks as chat actions (``kernel/blocks/plan.py``) but live in
their own folder beside the installation settings, with the ``s_`` prefix, so a setup packet can
never be decided as a chat action, nor the other way round.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from brain.kernel.blocks import plan as decision
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.onboarding import vault
from brain.onboarding.setup import connect, manage, vault_plan
from brain.onboarding.setup.binding import bind
from brain.onboarding.setup.env import Env
from brain.skills import registry as skill_registry

PREFIX = "s"


class SetupRefused(ValueError):
    """The decision cannot be used: changed, expired, decided, not clear assent, or stale."""


def store(env: Env) -> Path:
    folder = env.settings.parent / "setup-actions"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _visible(packet: dict[str, Any]) -> dict[str, Any]:
    shown = {k: packet[k] for k in ("id", "command", "preview", "digest", "expires_at", "status")}
    return shown | {
        "mode": "chat",
        "next_action": "Explain this preview to the owner in plain words, ask for their decision "
        "in chat, then run `unibrain "
        + ("manage_decide" if packet["command"].startswith("manage ") else "setup_decide")
        + "` with their exact words.",
    }


class Plan(Protocol):
    @property
    def state_digest(self) -> str: ...
    def preview(self) -> dict[str, Any]: ...


def _plan_vault(env: Env, args: dict[str, Any]) -> vault_plan.VaultPlan:
    return vault_plan.plan(env, Path(args["folder"]), args["name"])


def _plan_connect(env: Env, args: dict[str, Any]) -> connect.ConnectPlan:
    return connect.plan(env, permissions=args["permissions"])


# Each packet command: how to plan it again at decision time, and how to apply it.
STEPS: dict[str, tuple[Callable[[Env, dict[str, Any]], Any], Callable[[Env, Any], dict[str, Any]]]]
STEPS = {
    "setup vault": (_plan_vault, lambda env, selected: _apply(env, selected)),
    "setup client-connect": (_plan_connect, connect.apply),
    **{f"manage {name}": step for name, step in manage.OPERATIONS.items()},
}


def prepare_vault(env: Env, folder: Path, name: str | None, *, actor: str) -> dict[str, Any]:
    """Plan the vault step and store it for the owner's decision. Changes no vault files."""
    selected = vault_plan.plan(env, folder, name)
    arguments = {"folder": str(selected.root), "name": selected.name}
    return _store(env, "setup vault", arguments, selected, actor)


def prepare_connect(env: Env, *, permissions: bool, actor: str) -> dict[str, Any]:
    """Plan the client-connect step and store it for the owner's decision. Changes nothing."""
    arguments = {"permissions": permissions}
    return _store(env, "setup client-connect", arguments, _plan_connect(env, arguments), actor)


def prepare_manage(
    env: Env, operation: str, arguments: dict[str, Any], *, actor: str
) -> dict[str, Any]:
    """Plan an owner operation (plan/19) and store it for the owner's decision. Changes nothing."""
    if operation not in manage.OPERATIONS:
        raise ValueError("Choose one of: " + ", ".join(sorted(manage.OPERATIONS)) + ".")
    planner, _ = manage.OPERATIONS[operation]
    return _store(env, f"manage {operation}", arguments, planner(env, arguments), actor)


def _store(
    env: Env, command: str, arguments: dict[str, Any], selected: Plan, actor: str
) -> dict[str, Any]:
    packet: dict[str, Any] = {
        "version": 1,
        "id": decision.new_id(PREFIX),
        "actor": actor,
        "command": command,
        "arguments": arguments,
        "root": None,
        "session_id": None,
        "role": None,
        "status": "pending",
        "expires_at": decision.expiry(),
        "preview": selected.preview(),
        "state_digest": selected.state_digest,
    }
    decision.seal(packet)
    folder_path = store(env)
    with vault_lock(folder_path, by=actor):
        fileio.write_new(folder_path, f"{packet['id']}.json", json.dumps(packet))
    return _visible(packet)


def decide(
    env: Env, action_id: str, expected_digest: str, choice: str, confirmation: str, *, actor: str
) -> dict[str, Any]:
    """Apply, reject or rethink a prepared setup step with the owner's relayed decision."""
    if not decision.valid_id(action_id, PREFIX):
        raise ValueError("Invalid setup action reference.")
    if choice not in decision.CHOICES:
        raise ValueError(decision.BAD_CHOICE)
    folder_path = store(env)
    name = f"{action_id}.json"
    with vault_lock(folder_path, by=actor):
        raw = fileio.read_text(folder_path, name)
        if raw is None:
            raise KeyError(action_id)
        packet = json.loads(raw)
        if packet["actor"] != actor:
            raise SetupRefused("This decision belongs to the client that prepared it.")
        if reason := decision.stale(packet, expected_digest) or decision.unclear(
            choice, confirmation
        ):
            raise SetupRefused(reason)
        planner, applier = STEPS[packet["command"]]
        if choice == "approve":
            try:
                again = planner(env, packet["arguments"])
            except ValueError as exc:
                raise SetupRefused(f"Something changed after the preview: {exc}") from exc
            if again.state_digest != packet["state_digest"]:
                raise SetupRefused("Something changed after the preview. Plan the step again.")
        # Consumed under the lock before anything runs, so a decision is used once.
        packet["status"] = "executing" if choice == "approve" else choice
        packet["confirmation"] = confirmation.strip()
        fileio.replace(folder_path, name, json.dumps(packet))
    if choice != "approve":
        return {"status": choice, "applied": False, "feedback": confirmation}
    try:
        result = applier(env, again)
        packet["status"], packet["result"] = "completed", result
    except (OSError, ValueError) as exc:
        packet["status"], packet["result"] = "failed", {"error": str(exc)}
        raise
    finally:
        with vault_lock(folder_path, by=actor):
            fileio.replace(folder_path, name, json.dumps(packet))
    return result


def _apply(env: Env, selected: vault_plan.VaultPlan) -> dict[str, Any]:
    root, mode = selected.root, selected.mode
    if mode == "create":
        vault.create(root, vault.TEMPLATE_ROOT, selected.name or "", None)
    elif mode == "adopt":
        vault.adopt(root, vault.TEMPLATE_ROOT, selected.name or "", None)
    bind(env, root)
    skills = skill_registry.sync(root)
    return {
        "status": "completed",
        "applied": True,
        "vault": str(root),
        "mode": mode,
        "skills": {folder: len(names) for folder, names in skills.items()},
        "next_action": "Run `unibrain setup_status` for the next step.",
    }
