"""Exact, expiring chat decisions for consequential commands and vault maintenance."""

import json
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from brain.agency import policy
from brain.kernel.blocks import plan as decision
from brain.kernel.blocks.digest import sha256_bytes, sha256_json
from brain.kernel.blocks.paths import file_hashes
from brain.kernel.envelope import Envelope
from brain.kernel.io import fileio
from brain.kernel.io.lock import LOCK_FILE, vault_lock
from brain.kernel.notes.catalog import Catalog
from brain.onboarding import gate, management
from brain.onboarding.setup import local
from brain.orchestration import irreversible, views
from brain.orchestration.call_session import CallSession


def action_store() -> Path:
    return local.config_path().parent / "chat-actions"


def _plan(arguments: dict[str, Any]) -> management.Plan:
    if arguments.get("scope") == "record":
        return management.record_plan(arguments["ref"], forget=arguments.get("forget", False))
    if arguments.get("scope") == "records":
        return management.records_plan(arguments["refs"])
    return management.plan(arguments["scope"])


def _digest(value: Any) -> str:
    return sha256_json(value, sort_keys=True, default=str)


def snapshot(root: Path) -> str:
    return _digest(
        {
            "pending_recovery": sha256_bytes(management.journal_path().read_bytes())
            if management.journal_path().exists()
            else "none",
            "vault": file_hashes(
                root,
                skip={LOCK_FILE},
                skip_prefixes=("_brain/runtime/", "_brain/index/", "_brain/meaning/", ".git/"),
            ),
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
                str(p): sha256_bytes(value) if value is not None else None
                for p, value in plan.changes.items()
                if not management._ephemeral(plan, p)
            },
            "expected": {
                str(p): v for p, v in plan.expected.items() if not management._ephemeral(plan, p)
            },
        }
    )


def prepare(
    session: CallSession, command: str, arguments: dict[str, Any], *, copy_digest: str | None = None
) -> dict[str, Any]:
    root = session.root
    if local.bound_vault() != root.resolve():
        raise policy.PolicyError("Prepare this action for the configured vault.")
    with (
        vault_lock(action_store(), by=session.actor),
        vault_lock(root, by=session.actor) if root.exists() else nullcontext(),
    ):
        packet: dict[str, Any] = {
            "version": 1,
            "id": decision.new_id("a"),
            "actor": session.actor,
            "command": command,
            "arguments": arguments,
            "root": str(root.resolve()),
            "session_id": session.current().session_id,
            "role": session.role,
            "status": "pending",
            "expires_at": decision.expiry(),
        }
        if command == "maintenance":
            scope = arguments["scope"]
            if scope not in {*management.SCOPES, "record", "records"} and not scope.startswith(
                "attachments:"
            ):
                raise ValueError("Choose a supported reset scope.")
            selected = _plan(arguments)
            packet["state_digest"] = _manifest(selected)
            packet["preview"] = selected.preview()
            packet["preview"]["backup"] = (
                "No backup is created by this action. Ask about a backup before confirmation."
            )
            if selected.scope != "delete-attachments":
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
            if command == "document import":
                packet["preview"]["copy_digest"] = copy_digest
                packet["preview"]["effect"] = (
                    "Copy this exact original into the document archive. Migration only "
                    "extracts information. Approve only if you want the file itself copied."
                )
            elif command == "fix_ids":
                packet["preview"]["affected_records"] = [
                    entry.path
                    for entry in Catalog.scan(root).notes()
                    if entry.id is None and entry.type in session.registry
                ]
            elif command == "onboarding_finish":
                packet["preview"]["onboarding"] = gate.status(root, index=session.index)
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
                card, _ = views.export(
                    session.index,
                    session.registry,
                    arguments["ref"],
                    format=arguments.get("format", "md"),
                    access=session.access,
                    preview=True,
                    consent=None,
                )
                packet["preview"]["exported_content"] = card
            elif command in {"secret request", "request_confidential"}:
                packet["preview"]["effect"] = (
                    "Give this AI client the requested encrypted data for the stated purpose. "
                    "A cloud AI client may send it to its provider. Enter the password privately "
                    "after confirming; never paste credentials into chat."
                )
        decision.seal(packet)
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


def _checked(
    session: CallSession,
    packet: dict[str, Any],
    expected_digest: str,
    choice: str,
    confirmation: str,
) -> management.Plan | None:
    """Refuse a decision that does not match its preview; return the maintenance plan."""
    if packet["actor"] != session.actor or packet["role"] != session.role:
        raise policy.PolicyError("This decision belongs to the original client and role.")
    if packet["root"] != str(session.root.resolve()):
        raise policy.PolicyError("The configured vault changed. Prepare the action again.")
    if packet["session_id"] != session.current().session_id:
        raise policy.PolicyError("Continue this decision in the original session.")
    if reason := decision.stale(packet, expected_digest):
        raise policy.PolicyError(reason)
    if choice not in decision.CHOICES:
        raise ValueError(decision.BAD_CHOICE)
    if reason := decision.unclear(choice, confirmation):
        raise policy.PolicyError(reason)
    selected: management.Plan | None = None
    if choice == "approve":
        if local.bound_vault() != session.root.resolve():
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
    return selected


def _clear_saved_requests(root: str) -> None:
    """Delete saved chat requests for a vault; their previews can hold personal material."""
    for request_file in action_store().glob("a_*.json"):
        if request_file.is_symlink():
            continue
        try:
            saved = json.loads(request_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if saved.get("root") == root:
            request_file.unlink()


def _run_maintenance(
    session: CallSession,
    packet: dict[str, Any],
    path: str,
    selected: management.Plan,
    confirmation: str,
) -> Envelope:
    from brain.kernel.envelope import response

    backup = None
    if irreversible.needs_click(selected.scope):
        guarded = irreversible.guard(selected, confirmation, session.current().consent)
        if not guarded.pop("proceed"):
            packet["status"], packet["result"] = "cancelled", guarded
            fileio.replace(action_store(), path, json.dumps(packet))
            return response(guarded)
        backup = guarded["backup"]
    result = response(management.execute(selected, consent=session.current().consent))
    if backup and result["ok"] and isinstance(result["data"], dict):
        result["data"]["backup"] = backup
    if selected.scope == "delete-attachments":
        packet["status"] = "completed" if result["ok"] else "failed"
        packet["result"] = result
        fileio.replace(action_store(), path, json.dumps(packet))
        return result
    # Review previews can contain personal material. Never leave shadow
    # copies outside a reset vault; requests remain single use by absence.
    _clear_saved_requests(packet["root"])
    return result


def decide(
    session: CallSession, action_id: str, expected_digest: str, choice: str, confirmation: str
) -> Envelope:
    from brain.kernel.envelope import response

    if not decision.valid_id(action_id, "a"):
        raise ValueError("Invalid action reference.")
    path = f"{action_id}.json"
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
        selected = _checked(session, packet, expected_digest, choice, confirmation)
        packet["status"] = "executing" if choice == "approve" else choice
        packet["confirmation"] = confirmation.strip()
        fileio.replace(action_store(), path, json.dumps(packet))
    if choice != "approve":
        return response({"status": choice, "applied": False, "feedback": confirmation})
    context = session.consenting(action_id, confirmation)
    if packet["command"] == "document import":
        context = context.with_(copy_digest=packet["preview"]["copy_digest"])
    with session.scoped(context):
        if packet["command"] == "maintenance":
            assert selected is not None
            return _run_maintenance(session, packet, path, selected, confirmation)
        with vault_lock(session.root, by=session.actor):
            if snapshot(session.root) != packet["state_digest"]:
                raise policy.PolicyError("Files changed before execution. Review again.")
            result = session.dispatch(packet["command"], packet["arguments"])
    packet["status"] = "completed" if result["ok"] else "failed"
    packet["result"] = result
    fileio.replace(action_store(), path, json.dumps(packet))
    return result
