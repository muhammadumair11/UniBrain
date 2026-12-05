"""Exact, expiring chat decisions for consequential commands and vault maintenance."""

import datetime as dt
import hashlib
import json
from contextlib import nullcontext
from pathlib import Path
from typing import Any
from uuid import uuid4

from brain.agency import consent, policy
from brain.core import fileio
from brain.core.catalog import Catalog
from brain.core.lock import LOCK_FILE, vault_lock
from brain.interfaces.response import Envelope
from brain.onboarding import installation, management, vault
from brain.write import queue


def action_store() -> Path:
    return installation.config_path().parent / "chat-actions"


def _plan(arguments: dict[str, Any]) -> management.Plan:
    if arguments.get("scope") == "record":
        return management.record_plan(arguments["ref"], forget=arguments.get("forget", False))
    return management.plan(arguments["scope"])


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def snapshot(root: Path) -> str:
    return _digest(
        {
            "pending_recovery": hashlib.sha256(management.journal_path().read_bytes()).hexdigest()
            if management.journal_path().exists()
            else "none",
            "vault": {
                p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in vault._plain_files(root)
                if p.relative_to(root).as_posix() != LOCK_FILE
                and not p.relative_to(root)
                .as_posix()
                .startswith(("_brain/runtime/", "_brain/index/", "_brain/meaning/", ".git/"))
            },
        }
    )


def _manifest(plan: management.Plan) -> str:
    return _digest(
        {
            "scope": plan.scope,
            "root": str(plan.root),
            "inventory": {
                k: v
                for k, v in plan.inventory.items()
                if not management._ephemeral(plan, (plan.root or Path()) / k)
            },
            "changes": {
                str(p): hashlib.sha256(value).hexdigest() if value is not None else None
                for p, value in plan.changes.items()
                if not management._ephemeral(plan, p)
            },
            "expected": {
                str(p): v for p, v in plan.expected.items() if not management._ephemeral(plan, p)
            },
        }
    )


def prepare(session: Any, command: str, arguments: dict[str, Any]) -> dict[str, Any]:
    root = session.root
    if installation.bound_vault() != root.resolve():
        raise policy.PolicyError("Prepare this action for the configured vault.")
    with (
        vault_lock(action_store(), by=session.actor),
        vault_lock(root, by=session.actor) if root.exists() else nullcontext(),
    ):
        packet: dict[str, Any] = {
            "version": 1,
            "id": "a_" + uuid4().hex,
            "actor": session.actor,
            "command": command,
            "arguments": arguments,
            "root": str(root.resolve()),
            "session_id": session.permission_session if session.persistent else None,
            "role": session.role,
            "status": "pending",
            "expires_at": (dt.datetime.now(dt.UTC) + dt.timedelta(minutes=30)).isoformat(),
        }
        if command == "maintenance":
            scope = arguments["scope"]
            if scope not in {*management.SCOPES, "record"}:
                raise ValueError("Choose a supported reset scope.")
            selected = _plan(arguments)
            packet["state_digest"] = _manifest(selected)
            packet["preview"] = selected.preview()
            packet["preview"]["backup"] = (
                "No backup is created by this action. Ask about a backup before confirmation."
            )
            packet["preview"]["notice"] += (
                " Pending chat decisions and saved review previews for this vault are cleared."
            )
        else:
            packet["state_digest"] = snapshot(root)
            packet["preview"] = {
                "command": command,
                "arguments": arguments,
                "effect": "Execute this exact command against the current vault.",
            }
            if command == "fix_ids":
                packet["preview"]["affected_records"] = [
                    entry.path
                    for entry in Catalog.scan(root).notes()
                    if entry.id is None and entry.type in session.registry
                ]
            elif command == "onboarding_finish":
                from brain.onboarding import gate

                packet["preview"]["onboarding"] = gate.status(root)
            elif command == "maintenance recover":
                journal = management.journal_path()
                recovery = (
                    json.loads(journal.read_text(encoding="utf-8")) if journal.exists() else {}
                )
                packet["preview"]["restore"] = [
                    entry["path"] for entry in recovery.get("entries", [])
                ]
                packet["preview"]["effect"] = (
                    "Restore files from interrupted maintenance. Preserve later conflicting edits."
                )
            elif command == "view export":
                from brain.agency import views

                card, _ = views.export(
                    root,
                    session.registry,
                    arguments["ref"],
                    format=arguments.get("format", "md"),
                    access=session.access,
                    preview=True,
                )
                packet["preview"]["exported_content"] = card
            elif command in {"secret request", "request_confidential"}:
                packet["preview"]["effect"] = (
                    "Give this AI client the requested encrypted data for the stated purpose. "
                    "A cloud AI client may send it to its provider. Enter the password privately "
                    "after confirming; never paste credentials into chat."
                )
        packet["digest"] = _digest(packet)
        fileio.write_new(action_store(), f"{packet['id']}.json", json.dumps(packet))
    return visible(packet)


def visible(packet: dict[str, Any]) -> dict[str, Any]:
    return {
        key: packet[key] for key in ("id", "command", "preview", "digest", "expires_at", "status")
    } | {
        "mode": "chat",
        "applied": packet["status"] == "completed" and packet.get("result", {}).get("ok", False),
        "next_action": (
            "Explain the exact scope, ask for the user's decision in chat, then call action decide."
        ),
    }


def decide(
    session: Any, action_id: str, expected_digest: str, choice: str, confirmation: str
) -> Envelope:
    from brain.interfaces.dispatch import dispatch
    from brain.interfaces.response import response

    if (
        not action_id.startswith("a_")
        or len(action_id) != 34
        or any(c not in "0123456789abcdef" for c in action_id[2:])
    ):
        raise ValueError("Invalid action reference.")
    path = f"{action_id}.json"
    selected: management.Plan | None = None
    # Maintenance owns its own lock and can remove the root: never hold the vault
    # lock across execution. Consumption under this lock prevents duplicate runs.
    with (
        vault_lock(action_store(), by=session.actor),
        vault_lock(session.root, by=session.actor) if session.root.exists() else nullcontext(),
    ):
        raw = fileio.read_text(action_store(), path)
        if raw is None:
            raise KeyError(action_id)
        packet = json.loads(raw)
        if packet["actor"] != session.actor or packet["role"] != session.role:
            raise policy.PolicyError("This decision belongs to the original client and role.")
        if packet["root"] != str(session.root.resolve()):
            raise policy.PolicyError("The configured vault changed. Prepare the action again.")
        if packet["session_id"] and packet["session_id"] != session.permission_session:
            raise policy.PolicyError("Continue this decision in the original session.")
        original = {k: v for k, v in packet.items() if k != "digest"}
        if (
            packet["status"] != "pending"
            or packet["digest"] != expected_digest
            or _digest(original) != expected_digest
        ):
            raise policy.PolicyError(
                "This action changed or was already decided. Prepare it again."
            )
        if dt.datetime.now(dt.UTC) >= dt.datetime.fromisoformat(packet["expires_at"]):
            raise policy.PolicyError("This action expired. Prepare a fresh preview.")
        if choice not in {"approve", "reject", "rethink"}:
            raise ValueError("Choose approve, reject or rethink.")
        if not confirmation.strip() or (
            choice == "approve" and not queue._clear_assent(confirmation)
        ):
            raise policy.PolicyError("Relay the user's explicit decision; do not invent assent.")
        if choice == "approve":
            if installation.bound_vault() != session.root.resolve():
                raise policy.PolicyError("The vault binding changed after preview.")
            if packet["command"] == "maintenance":
                selected = _plan(packet["arguments"])
                current = _manifest(selected)
            else:
                current = snapshot(session.root)
            if current != packet["state_digest"]:
                raise policy.PolicyError(
                    "Files changed after preview. Prepare and review a fresh action."
                )
        packet["status"] = "executing" if choice == "approve" else choice
        packet["confirmation"] = confirmation.strip()
        fileio.replace(action_store(), path, json.dumps(packet))
    if choice != "approve":
        return response({"status": choice, "applied": False, "feedback": confirmation})
    with consent.decision(session.actor, action_id, confirmation):
        if packet["command"] == "maintenance":
            assert selected is not None
            result = response(management.execute(selected))
            # Review previews can contain personal material. Never leave shadow
            # copies outside a reset vault; requests remain single use by absence.
            for request_file in action_store().glob("a_*.json"):
                if request_file.is_symlink():
                    continue
                try:
                    saved = json.loads(request_file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if saved.get("root") == packet["root"]:
                    request_file.unlink()
            return result
        else:
            with vault_lock(session.root, by=session.actor):
                if snapshot(session.root) != packet["state_digest"]:
                    raise policy.PolicyError("Files changed before execution. Review again.")
                result = dispatch(session, packet["command"], packet["arguments"])
    packet["status"] = "completed" if result["ok"] else "failed"
    packet["result"] = result
    fileio.replace(action_store(), path, json.dumps(packet))
    return result
