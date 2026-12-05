"""Fail-closed initialization policy shared by all product entry points."""

import json
import sqlite3
from pathlib import Path
from typing import Any

from ruamel.yaml.error import YAMLError

from brain.core import fileio
from brain.core.lock import vault_lock
from brain.history import changelog
from brain.index.store import IndexUnavailableError
from brain.interfaces.response import Envelope, message, response
from brain.onboarding import installation, recipe

DECISIONS = "_brain/onboarding/decisions.json"
REQUIRED = frozenset(
    {
        "profile:name",
        "profile:preferred_name",
        "profile:timezone",
        "value:statement",
        "aspiration:statement",
        "constitution:red_lines",
        "file:_brain/dial.yaml",
        "file:_brain/privacy.yaml",
        "self setup:choices",
        "note:tags:ai-boundaries",
    }
)
SETUP_COMMANDS = frozenset(
    {
        "onboarding",
        "action decide",
        "action list",
        "maintenance plan",
        "maintenance record",
        "review decide",
        "onboarding_submit",
        "onboarding_cv",
        "onboarding_edit",
        "onboarding_decide",
        "onboarding_finish",
        "onboarding_privacy",
        "configuration propose",
        "configuration options",
        "clients propose",
        "delegation show",
        "delegation suggest",
        "types",
        "template",
        "doctor",
        "check",
        "dial show",
        "dial set",
        "self setup",
        "review list",
        "review show",
        "review confirm",
        "review cancel",
        "review renew",
        "review wait",
        "permissions matrix",
        "permissions show",
        "permissions explain",
        "permissions digest",
        "permissions context",
        "lock",
    }
)


def item_id(template: str, rule: str, expected: str | None) -> str:
    return f"{template}:{rule}" + (f":{expected}" if expected is not None else "")


def decisions(root: Path) -> dict[str, Any]:
    raw = fileio.read_text(root, DECISIONS)
    data = json.loads(raw) if raw else {}
    if not isinstance(data, dict):
        raise ValueError("Invalid onboarding decisions; repair them locally.")
    return data


def save_decision(root: Path, key: str, value: str, *, by: str = "owner") -> str:
    with vault_lock(root, by=by):
        previous = fileio.read_text(root, DECISIONS)
        data = decisions(root)
        data[key] = value
        change = changelog.apply_changes(
            root,
            op="onboarding_decision",
            by=by,
            files=[changelog.FileChange(DECISIONS, previous, json.dumps(data) + "\n")],
        )
    return change.id


def status(root: Path | None = None) -> dict[str, Any]:
    """Report corrupt state as a setup block rather than dropping the client connection."""
    try:
        return _status(root)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        sqlite3.Error,
        YAMLError,
        IndexUnavailableError,
    ):
        return {
            "status": "setup-required",
            "stage": "repair",
            "ready": False,
            "next_action": "Run unibrain doctor locally. Use unibrain setup --rebind to "
            "repair damaged installation settings or onboarding decisions. Correct damaged "
            "vault configuration locally before retrying; normal operations remain locked.",
        }


def _status(root: Path | None = None) -> dict[str, Any]:
    from brain.agency import dial, settings
    from brain.interfaces.registry import load_registry
    from brain.write import queue

    if installation.config_path().with_suffix(".pending.json").exists():
        return {
            "status": "setup-required",
            "stage": "recovery",
            "ready": False,
            "next_action": "Run uv run unibrain recover in your own terminal to recover "
            "the interrupted management operation.",
        }

    bound: Path | None = None

    def blocked(stage: str, action: str) -> dict[str, Any]:
        return {
            "status": "setup-required",
            "stage": stage,
            "ready": False,
            "vault": str(bound) if bound else None,
            "next_action": action,
        }

    if not installation.obsidian():
        return blocked(
            "obsidian",
            "Install Obsidian from https://obsidian.md/download, then run "
            "unibrain setup locally to verify it.",
        )
    bound = installation.bound_vault()
    if bound is None:
        return blocked("vault", "Run unibrain setup: choose where to create or adopt your vault.")
    if root is not None and root.resolve() != bound:
        return blocked(
            "vault-mismatch",
            "Use this installation's configured vault. "
            "Only the owner can change it with unibrain setup --rebind.",
        )
    if not (bound / "_brain/manifest.json").is_file() or not (bound / ".obsidian").is_dir():
        return blocked(
            "vault-unavailable",
            "Restore the configured vault or run "
            "unibrain setup --rebind locally. No replacement is selected automatically.",
        )
    manifest = json.loads((bound / "_brain/manifest.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("version") != 1:
        raise ValueError("Invalid vault manifest.")
    selected = decisions(bound)
    if selected.get("opened") not in {"confirmed", "launched"}:
        return blocked(
            "open-vault",
            "Run uv run unibrain setup in your own terminal to open the configured "
            "vault in Obsidian and continue onboarding.",
        )
    progress = recipe.progress(bound, load_registry(bound))
    pending_approvals = (
        len(queue.list_proposals(bound, queue.ProposalStatus.PENDING))
        if selected.get("finished") != "confirmed"
        else 0
    )
    if progress["status"] != "complete":
        return {
            **progress,
            "status": "setup-required",
            "stage": "onboarding",
            "ready": False,
            "vault": str(bound),
            "pending_approvals": pending_approvals,
            "next_action": (
                "Show the pending setup proposals and ask for decisions in chat. "
                "Then continue the remaining onboarding items."
                if pending_approvals
                else "Guide the next onboarding item. Use onboarding_submit or onboarding_edit "
                "for records; confirm consequential choices in chat."
            ),
        }
    dial.load(bound)
    settings.privacy(bound)
    if pending_approvals:
        return blocked(
            "approvals",
            "Confirm the pending proposals in chat. Use review confirm with the displayed digest.",
        )
    if selected.get("finished") != "confirmed":
        return blocked(
            "finish", "Review onboarding, then ask to finish in chat using onboarding_finish."
        )
    return {
        **progress,
        "status": "ready",
        "stage": "ready",
        "ready": True,
        "vault": str(bound),
        "next_action": "Call session_start and begin normal use.",
    }


def rejection(state: dict[str, Any]) -> Envelope:
    return response(
        state,
        errors=[
            message(
                "setup-required",
                "UniBrain is locked until Obsidian and onboarding are complete.",
                state["next_action"],
            )
        ],
    )


def check(root: Path | None, command: str) -> Envelope | None:
    try:
        state = status(root)
        if (
            command
            in {
                "maintenance plan",
                "maintenance record",
                "maintenance recover",
                "action decide",
                "action list",
            }
            and root is not None
            and installation.bound_vault() == root.resolve()
        ):
            # Each command independently verifies binding, scope and the exact
            # preview. A missing vault must still be disconnectable/resettable.
            return None
        if state["ready"]:
            return None
        if state["stage"] == "open-vault" and command in {
            "onboarding",
            "onboarding_decide",
            "action decide",
            "doctor",
            "check",
        }:
            return None
        if state["stage"] in {"onboarding", "approvals", "finish"}:
            if command in SETUP_COMMANDS:
                return None
            if command == "session_start":
                return rejection(state)
        elif command in {"doctor", "onboarding"}:
            return None
        return rejection(state)
    except (OSError, ValueError, KeyError, TypeError):
        return rejection(
            {
                "status": "setup-required",
                "stage": "repair",
                "ready": False,
                "next_action": "Run unibrain setup locally to repair installation "
                "or vault settings. Normal operations remain locked.",
            }
        )
