"""Fail-closed initialization policy shared by all product entry points."""

import json
import sqlite3
from pathlib import Path
from typing import Any

from ruamel.yaml.error import YAMLError

from brain.index.store import Index, IndexUnavailableError
from brain.kernel import settings
from brain.kernel.envelope import Envelope, message, response
from brain.kernel.types import TypeRegistryError
from brain.kernel.types.resolve import load_registry
from brain.onboarding import checklist
from brain.onboarding.choices import decisions
from brain.onboarding.setup import discovery, local
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.steps.identity import Identity
from brain.onboarding.setup.steps.master_password import MasterPassword
from brain.secrets import store as secret_store
from brain.write import queue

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
        "onboarding_track",
        "onboarding_revisit",
        "onboarding_import",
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
        "permissions presets",
        "permissions rules",
        "permissions preset",
        "permissions digest",
        "permissions context",
        "lock",
    }
)


# Stages that mirror one setup step each. Their guidance is that step's own action, so the gate
# and setup_status can never tell different next actions for the same state. Only steps whose
# action text is the same on every machine qualify: the obsidian stage stays on its own static
# text because the step names this computer's install command.
_STAGE_STEPS = {
    "identity": Identity(),
    "password": MasterPassword(),
}


def _shared_action(step: Any, fallback: str, env: Env | None) -> str:
    try:
        return step.assess(step.probe(env or Env.current()), {}).action or fallback
    except (OSError, ValueError, KeyError, TypeError):
        return fallback


def status(
    root: Path | None = None, *, index: Index | None, env: Env | None = None
) -> dict[str, Any]:
    """Report corrupt state as a setup block rather than dropping the client connection.

    Inside a command pass the command's index handle, so the gate's refresh is the command's
    one refresh. Outside a command pass ``index=None``: the check then uses its own handle.
    """
    state = _verdict(root, index, env)
    step = _STAGE_STEPS.get(state["stage"])
    if step is not None:
        state["next_action"] = _shared_action(step, state["next_action"], env)
    return state


def stage(
    root: Path | None = None, *, index: Index | None, env: Env | None = None
) -> dict[str, Any]:
    """The verdict without shared guidance, for callers inside the setup flow.

    Decorating a verdict asks the flow's own steps for their action, so the flow's handoff step
    reads the gate this way instead of re-entering the flow through it.
    """
    return _verdict(root, index, env)


def _verdict(root: Path | None, index: Index | None, env: Env | None = None) -> dict[str, Any]:
    try:
        return _status(root, index) if env is None else _status(root, index, env)
    except TypeRegistryError as exc:
        problems = [str(problem) for problem in exc.problems]
        return {
            "status": "setup-required",
            "stage": "repair",
            "ready": False,
            "cause": "invalid-type-definition",
            "code": exc.code,
            "files": sorted({str(problem.file) for problem in exc.problems}),
            "problems": problems,
            "next_action": "Correct the type definition and run manage_status again. "
            "Leave the installation and notes intact. " + " ".join(problems),
        }
    except PermissionError:
        # The client cannot reach the vault or its settings. Nothing is damaged: resetting or
        # rebinding would lose a working setup.
        return {
            "status": "setup-required",
            "stage": "vault-access",
            "ready": False,
            "next_action": "This AI client cannot open the vault or UniBrain's settings. Give it "
            "read/write access to the vault folder (or run it where it has access). Do not "
            "reset or rebind: the setup itself is intact.",
        }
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
            "next_action": "Run `uv run unibrain manage_status`: it names the repair to plan and "
            "decide in chat (damaged installation settings or onboarding decisions). Normal "
            "operations remain locked until then.",
        }


def _blocked(stage: str, action: str, bound: Path | None) -> dict[str, Any]:
    return {
        "status": "setup-required",
        "stage": stage,
        "ready": False,
        "vault": str(bound) if bound else None,
        "next_action": action,
    }


def _progress(
    bound: Path, selected: dict[str, Any], index: Index | None
) -> tuple[dict[str, Any], int]:
    """The onboarding checklist progress and the number of pending setup proposals."""
    progress = checklist.progress(
        index if index is not None else Index(bound), load_registry(bound)
    )
    pending_approvals = (
        len(queue.list_proposals(bound, queue.ProposalStatus.PENDING))
        if selected.get("finished") != "confirmed"
        else 0
    )
    return progress, pending_approvals


def _onboarding_required(
    progress: dict[str, Any], bound: Path, pending_approvals: int
) -> dict[str, Any]:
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


def _completed(
    progress: dict[str, Any], bound: Path, selected: dict[str, Any], pending_approvals: int
) -> dict[str, Any]:
    if pending_approvals:
        return _blocked(
            "approvals",
            "Confirm the pending proposals in chat. Use review confirm with the displayed digest.",
            bound,
        )
    if selected.get("finished") != "confirmed":
        return _blocked(
            "finish",
            "Review onboarding, then ask to finish in chat using onboarding_finish.",
            bound,
        )
    return {
        **progress,
        "status": "ready",
        "stage": "ready",
        "ready": True,
        "vault": str(bound),
        "next_action": "Call session_start and begin normal use."
        + (
            " Reopened onboarding sections are listed under revisiting: ask those items one "
            "at a time when it suits the owner, then close the section with onboarding_revisit "
            "SECTION --done."
            if progress["revisiting"]
            else ""
        ),
    }


def _status(root: Path | None, index: Index | None, env: Env | None = None) -> dict[str, Any]:
    from brain.agency import dial

    if (env.settings if env else local.config_path()).with_suffix(".pending.json").exists():
        return {
            "status": "setup-required",
            "stage": "recovery",
            "ready": False,
            "next_action": "Run `uv run unibrain manage_plan recover` and decide it in chat to "
            "recover the interrupted management operation.",
        }

    current = env or Env.current()
    if not discovery.obsidian_app(current):
        return _blocked(
            "obsidian",
            "Install Obsidian from https://obsidian.md/download. Run `uv run unibrain "
            "setup_status`: it names an install command for this computer and checks again.",
            None,
        )
    bound = env.bound_vault() if env else local.bound_vault()
    if bound is None:
        return _blocked(
            "vault",
            "Run `uv run unibrain setup_status`: it walks through choosing, creating or "
            "adopting the vault, with the owner's decision in chat.",
            bound,
        )
    if root is not None and root.resolve() != bound:
        return _blocked(
            "vault-mismatch",
            "Use this installation's configured vault. To switch, plan it with "
            "`uv run unibrain manage_plan vault-move --folder PATH` and decide it in chat.",
            bound,
        )
    if not (bound / "_brain/manifest.json").is_file() or not (bound / ".obsidian").is_dir():
        return _blocked(
            "vault-unavailable",
            "Run `uv run unibrain manage_status`: it explains how to reconnect a moved vault, "
            "restore a backup or set up a new one. No replacement is selected automatically.",
            bound,
        )
    manifest = json.loads((bound / "_brain/manifest.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("version") != 1:
        raise ValueError("Invalid vault manifest.")
    if not Identity().probe(current)["recorded"]:
        return _blocked(
            "identity",
            "Ask the owner for their name, then run `uv run unibrain setup_apply identity "
            "--name NAME`.",
            bound,
        )
    if not (bound / secret_store.CONFIG).is_file():
        return _blocked(
            "password",
            "Run `uv run unibrain setup_apply master-password`: the owner types the master "
            "password in a private window, never in chat.",
            bound,
        )
    selected = decisions(bound)
    progress, pending_approvals = _progress(bound, selected, index)
    if progress["status"] != "complete":
        return _onboarding_required(progress, bound, pending_approvals)
    dial.load(bound)
    settings.privacy(bound)
    return _completed(progress, bound, selected, pending_approvals)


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


def check(root: Path | None, command: str, *, index: Index | None) -> Envelope | None:
    """Block a command until setup and onboarding allow it; ``index`` as for ``status``."""
    try:
        state = status(root, index=index)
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
            and local.bound_vault() == root.resolve()
        ):
            # Each command independently verifies binding, scope and the exact
            # preview. A missing vault must still be disconnectable/resettable.
            return None
        if state["ready"]:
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
                "next_action": "Run `uv run unibrain manage_status` to repair installation or "
                "vault settings. Normal operations remain locked.",
            }
        )
