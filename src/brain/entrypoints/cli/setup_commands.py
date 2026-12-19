"""The AI-facing setup commands. They need no vault and act only through the setup engine."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from brain.entrypoints.cli.invocation import Invocation
from brain.entrypoints.cli.output import emit
from brain.kernel.envelope import Envelope, failure, response

if TYPE_CHECKING:
    from brain.onboarding.setup.env import Env

NAMES = frozenset(
    {
        "setup_status",
        "setup_plan",
        "setup_decide",
        "setup_apply",
        "manage_status",
        "manage_plan",
        "manage_decide",
    }
)


def _actor(call: Invocation) -> str:
    """The AI client calling, or the owner at their own terminal."""
    return f"ai:{call.shell_client}" if call.shell_client else "owner"


def run(call: Invocation) -> int | None:
    if call.name not in NAMES:
        return None
    return emit(_result(call), compact=call.compact)


def _setup_plan(call: Invocation, env: Env) -> Envelope:
    """Preview a setup step: connecting the client, or creating or choosing the vault."""
    from brain.onboarding.setup import actions

    args = call.args
    if args["step"] == "client-connect":
        permissions = not args.get("skip_permissions")
        return response(actions.prepare_connect(env, permissions=permissions, actor=_actor(call)))
    folder: Path | None = args.get("folder")
    if folder is None:
        return failure("arguments", "Give the vault folder.", "Add --folder PATH.")
    return response(actions.prepare_vault(env, folder, args.get("name"), actor=_actor(call)))


def _setup_apply(call: Invocation, env: Env) -> Envelope:
    """Apply a setup step that needs no preview."""
    from brain.onboarding.setup import apply

    args = call.args
    step = args["step"]
    if step == "identity":
        return response(apply.identity(env, args.get("name") or ""))
    if step == "master-password":
        return response(apply.master_password(env))
    raise KeyError(step)


def _result(call: Invocation) -> Envelope:
    # Loaded only for these commands, so CLI startup stays as fast as before.
    from brain.onboarding.setup import actions, private_input
    from brain.onboarding.setup.env import Env
    from brain.onboarding.setup.flow import status
    from brain.onboarding.setup.private_input import NeedsOwnerTerminal
    from brain.secrets.store import SecretStoreError

    # Only the owner's own call may answer a missing window by typing here (D19).
    private_input.TYPED_FALLBACK = _actor(call) == "owner"
    env, args = Env.current(), call.args
    try:
        if call.name == "setup_status":
            return response(status(env))
        if call.name == "setup_plan":
            return _setup_plan(call, env)
        if call.name == "manage_status":
            from brain.onboarding.setup import manage

            return response(manage.status(env))
        if call.name == "manage_plan":
            arguments = {
                key: str(value)
                for key in ("destination", "archive", "folder", "name")
                if (value := args.get(key)) is not None
            }
            return response(
                actions.prepare_manage(env, args["operation"], arguments, actor=_actor(call))
            )
        if call.name in {"setup_decide", "manage_decide"}:
            return response(
                actions.decide(
                    env,
                    args["action"],
                    args["digest"],
                    args["decision"],
                    args["confirmation"],
                    actor=_actor(call),
                )
            )
        return _setup_apply(call, env)
    except actions.SetupRefused as exc:
        return failure("setup-refused", str(exc), "Plan the step again and ask the owner again.")
    except NeedsOwnerTerminal as exc:
        return failure("private-input", str(exc), "Never ask for the password in chat.")
    except SecretStoreError as exc:  # for example a wrong backup password
        return failure("secret-store", str(exc), "Plan the step again and try once more.")
    except KeyError:
        return failure("not-found", "No such setup action.", "Plan the step again.")
