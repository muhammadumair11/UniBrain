"""Store or replace a credential: the value goes from the owner's keyboard into the vault.

The AI names the secret note (a ``secret`` record it may create with the engine); the owner types
the vault's master password and the value in the private window. The AI never sees either.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from brain.kernel.blocks.digest import sha256_json
from brain.kernel.notes.catalog import Catalog
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.manage.common import _cancelled, _vault
from brain.secrets import store as secret_store
from brain.write import edit


@dataclass
class Credential:
    root_name: str
    note_id: str
    title: str
    path: str
    rotate: bool
    stored: bool

    @property
    def state_digest(self) -> str:
        return sha256_json(
            {"id": self.note_id, "path": self.path, "rotate": self.rotate, "stored": self.stored}
        )

    def preview(self) -> dict[str, Any]:
        verb = "Replace the stored value of" if self.rotate else "Store a value for"
        return {
            "operation": "credential-rotate" if self.rotate else "credential-add",
            "credential": f"{verb} {self.title} ({self.path})",
            "notice": "The owner types the vault's master password, then the value twice, in a "
            "private window. The value is encrypted in the vault and never shown in chat.",
        }


def _plan(env: Env, args: dict[str, Any], *, rotate: bool) -> Credential:
    root = _vault(env)
    catalog = Catalog.scan(root)
    path, problem = edit.locate(catalog, str(args.get("name") or ""))
    entry = catalog.get(path) if path else None
    note_id = catalog.id_for_path(path) if path else None
    if path is None or entry is None or entry.type != "secret" or note_id is None:
        detail = problem.message if problem else "Select a secret note by its title or ID."
        raise ValueError(f"{detail} Create a `secret` record first if needed.")
    try:
        secret_store.encrypted_value(root, note_id)
        stored = True
    except secret_store.SecretStoreError:
        stored = False
    if stored != rotate:
        raise ValueError(
            "This credential already has a value; replace it with credential-rotate."
            if stored
            else "This credential has no value yet; store one with credential-add."
        )
    return Credential(root.name, note_id, entry.title or path, path, rotate, stored)


def plan_credential_add(env: Env, args: dict[str, Any]) -> Credential:
    return _plan(env, args, rotate=False)


def plan_credential_rotate(env: Env, args: dict[str, Any]) -> Credential:
    return _plan(env, args, rotate=True)


def apply_credential(env: Env, selected: Credential) -> dict[str, Any]:
    root = _vault(env)
    master = env.secret("master-unlock", str(root))
    if not master:
        return _cancelled("stored")
    key = secret_store.authenticate(root, master)  # raises on a wrong master password
    value = env.secret("credential", selected.title)
    if not value:
        return _cancelled("stored")
    secret_store.save(root, selected.note_id, key, value, rotate=selected.rotate)
    return {"status": "completed", "applied": True, "id": selected.note_id, "stored": True}
