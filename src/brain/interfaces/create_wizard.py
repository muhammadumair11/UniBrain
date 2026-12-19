"""The owner's ``create`` command: name a new vault, set its password, and bind it.

A front end on the same setup engine as ``unibrain setup``; it only creates, never adopts.
"""

import importlib.util
from pathlib import Path
from typing import Any

from brain.interfaces.interaction import ArgumentError, Owner
from brain.kernel.envelope import Envelope, encode, response
from brain.kernel.io import fileio
from brain.onboarding import gate
from brain.onboarding import vault as lifecycle
from brain.onboarding.setup import binding, discovery
from brain.onboarding.setup.env import Env

MEANING = "_brain/meaning.yaml"
RECOVERY = (
    "UniBrain vault: {root}\nKeep a separate copy of the vault and its master password.\n"
    "Enter the saved password locally when unlocking the vault.\n"
    "Password storage location (fill this in and keep it safe): __________________\n"
)


def _ask_root(ui: Owner) -> Path:
    name = ui.ask("Vault name: ").strip()
    if (
        not name
        or name in {".", ".."}
        or any(char in name for char in '/\\:*?"<>|')
        or name.endswith(".")
    ):
        raise ArgumentError("Choose a simple vault name.")
    location = ui.ask("Parent folder: ").strip() or "."
    return (Path(location).expanduser() / name).resolve()


def create_vault(root: Path | None, args: dict[str, Any], ui: Owner) -> Envelope:
    from brain.interfaces.setup_wizard import folder

    env = Env.current()
    root = folder(root or _ask_root(ui), env)
    existing = env.bound_vault()
    if existing is not None and existing != root:
        raise ArgumentError("This installation already has a vault. Use setup --rebind locally.")
    if not discovery.obsidian_app(env):
        return gate.rejection(gate.status(index=None))
    owner = ui.ask("Owner name: ").strip()
    password = ui.password("New master password: ", confirm=True)
    lifecycle.create(root, args["template"], owner, password)
    binding.bind(env, root)
    ui.tell("The master password is required to open encrypted data and cannot be recovered.")
    if (
        ui.ask("Save printable recovery instructions beside the vault? [y/N] ").strip().lower()
        == "y"
    ):
        file = root.with_name(root.name + "-recovery.txt")
        try:
            fileio.write_new(file.parent, file.name, RECOVERY.format(root=root))
        except FileExistsError:
            ui.tell(f"Recovery instructions already exist at {file}.")
    if importlib.util.find_spec("fastembed") and fileio.read_text(root, MEANING) is None:
        fileio.write_new(
            root, MEANING, "model: sentence-transformers/all-MiniLM-L6-v2\n"
        )  # English-only default
    if args["setup_ai"]:
        from brain.interfaces.client_setup import configure_clients

        ui.tell(encode(configure_clients(root, ui)))
    if args["open"]:
        ui.tell(f"In Obsidian, use Open folder as vault for {root} if it has not been added yet.")
        from urllib.parse import urlencode

        env.open_url("obsidian://open?" + urlencode({"path": str(root / "Home.md")}))
    return response({"vault": str(root), "onboarding": gate.status(root, index=None)})
