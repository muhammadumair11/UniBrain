"""Configure the AI clients found on this machine (``setup_ai``), each change shown first.

Moved unchanged from the old create flow; part 3 of P6 replaces it with the client-connect step.
"""

from pathlib import Path

from brain.interfaces.interaction import Owner
from brain.kernel.envelope import Envelope, message, response
from brain.onboarding.setup import clients
from brain.onboarding.setup.env import Env
from brain.skills import registry as skill_registry


def configure_clients(root: Path, ui: Owner, *, preview: bool = False) -> Envelope:
    def approve(path: Path, patch: str) -> bool:
        ui.tell(f"Configuration: {path}\n{patch}")
        if preview:
            return False
        return ui.ask("Apply this configuration? [y/N] ").strip().lower() in {"y", "yes"}

    changed = {}
    warnings = []
    for name, path in clients.detected(Env.current()).items():
        try:
            changed[name] = clients.update(path, root, name, ask=approve)
        except (OSError, ValueError) as exc:
            changed[name] = "failed"
            warnings.append(
                message("client-config", f"{name}: {exc}", "Check the config and rerun setup_ai.")
            )
    skills = {} if preview else skill_registry.sync(root)
    try:
        changed["ask-before-send"] = ", ".join(
            f"{name} {state}"
            for name, state in clients.update_permissions(root, ask=approve).items()
        )
    except (OSError, ValueError) as exc:
        warnings.append(
            message("client-permissions", str(exc), "Edit the file and rerun setup_ai.")
        )
    return response(
        {
            "clients": changed,
            "preview": preview,
            "skills": {folder: len(names) for folder, names in skills.items()},
            "manual_stdio": clients.command(root, "custom-client"),
        },
        warnings=warnings,
    )
