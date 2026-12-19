"""Switch to another vault, recover an interrupted operation, and repair damaged state.

Switching hands over authority: the new vault's own permission settings and grants decide what
the AI may do. So the preview and the Confirm window show them, and the owner clicks Confirm in
the private window; that review is the real safeguard. The owner also types that vault's master
password there, which shows they know it, but proves less than it seems: the password file is a
plain file, so a prepared vault could carry a copy of the owner's.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brain.kernel.blocks.digest import sha256_bytes, sha256_json
from brain.onboarding import choices, management, vault
from brain.onboarding.setup import binding, repair
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.manage.common import CHAT, _cancelled, _vault
from brain.secrets import store as secret_store


def _hash(path: Path) -> str | None:
    return sha256_bytes(path.read_bytes()) if path.is_file() else None


def _rules(root: Path) -> dict[str, Any]:
    """What the target vault would let the AI do, as far as its settings can be read."""
    from brain.agency import permissions
    from brain.kernel import settings

    facts: dict[str, Any] = {}
    try:
        facts["autonomy"] = settings.autonomy(root)
        facts["grants"] = len(permissions.load(root).get("grants", []))
    except (OSError, ValueError, TypeError):
        facts["settings"] = "unreadable; review them after switching"
    try:
        facts["onboarding_finished"] = choices.decisions(root).get("finished") == "confirmed"
    except (OSError, ValueError, TypeError):
        facts["onboarding_finished"] = False
    return facts


@dataclass
class VaultMove:
    current: str | None
    target: Path
    rules: dict[str, Any]
    files: dict[str, str | None] = field(default_factory=dict)

    @property
    def state_digest(self) -> str:
        return sha256_json({"current": self.current, "target": str(self.target), **self.files})

    def preview(self) -> dict[str, Any]:
        return {
            "operation": "vault-move",
            "from": self.current,
            "to": str(self.target),
            "target_rules": self.rules,
            "keep": ["The notes in both vaults are not changed"],
            "notice": "The owner clicks Confirm and types the target vault's master password in "
            "a private window. Afterwards the target vault's own permission settings and grants "
            "apply.",
        }


def plan_vault_move(env: Env, args: dict[str, Any]) -> VaultMove:
    target = Path(args["folder"]).expanduser().resolve()
    try:
        current = env.bound_vault()
    except ValueError as exc:
        raise ValueError(
            f"{exc} Repair them first: `unibrain manage_plan repair-settings`."
        ) from exc
    if current is not None and current == target:
        raise ValueError("That vault is already connected.")
    if not (target / vault.MANIFEST).is_file() or not (target / ".obsidian").is_dir():
        raise ValueError("Choose an initialized UniBrain Obsidian vault.")
    if not (target / secret_store.CONFIG).is_file():
        raise ValueError("That vault has no master password, so switching to it cannot be proved.")
    watched = (vault.MANIFEST, secret_store.CONFIG, choices.DECISIONS)
    files = {name: _hash(target / name) for name in watched}
    return VaultMove(str(current) if current else None, target, _rules(target), files)


def apply_vault_move(env: Env, selected: VaultMove) -> dict[str, Any]:
    lines = [
        f"From: {selected.current or 'no vault'}",
        f"To: {selected.target}",
        "Its permission level: " + str(selected.rules.get("autonomy", "unreadable")),
        "Its standing grants: " + str(selected.rules.get("grants", "unreadable")),
    ]
    if not env.confirm("Switch this installation to another vault", lines):
        return _cancelled("switched")
    password = env.secret("vault-open", str(selected.target))
    if not password:
        return _cancelled("switched")
    secret_store.authenticate(selected.target, password)  # raises on a wrong password
    binding.bind(env, selected.target, replace=True)
    return {
        "status": "completed",
        "applied": True,
        "vault": str(selected.target),
        "next_action": "Run `unibrain setup_status` for the next step.",
    }


@dataclass
class Recover:
    journal: str
    summary: dict[str, Any]

    @property
    def state_digest(self) -> str:
        return self.journal

    def preview(self) -> dict[str, Any]:
        return {
            "operation": "recover",
            **self.summary,
            "notice": "Puts back the files an interrupted operation changed. Files edited after "
            "the interruption stop the recovery instead of being overwritten.",
        }


def plan_recover(env: Env, args: dict[str, Any]) -> Recover:
    path = management.journal_path()
    if not path.is_file():
        raise ValueError("No interrupted operation.")
    raw = path.read_bytes()
    packet = json.loads(raw)
    entries = [packet["entries"][i] for i in packet["done"]]
    summary = {
        "interrupted": packet.get("scope"),
        "vault": packet.get("root"),
        "restore": [e["path"] for e in entries if e["backup"]],
        "remove": [e["path"] for e in entries if not e["backup"]],
    }
    return Recover(sha256_bytes(raw), summary)


def apply_recover(env: Env, selected: Recover) -> dict[str, Any]:
    return {"status": "completed", "applied": True, **management.recover(consent=CHAT)}


@dataclass
class Repair:
    kind: str
    file: Path
    digest: str
    root: Path | None = None

    @property
    def state_digest(self) -> str:
        return self.digest

    def preview(self) -> dict[str, Any]:
        after = {
            "settings": "The vault is no longer connected; reconnect it with "
            "`unibrain manage_plan vault-move --folder PATH`.",
            "decisions": "Onboarding answers stay; finished choices are asked again.",
        }[self.kind]
        return {
            "operation": f"repair-{self.kind}",
            "replace": [str(self.file)],
            "keep": [
                "A copy of the damaged file" if self.kind == "settings" else "The change history",
                "The vault's notes",
            ],
            "notice": after,
        }


def plan_repair_settings(env: Env, args: dict[str, Any]) -> Repair:
    path = env.settings
    try:
        env.read_settings()
    except ValueError:
        return Repair("settings", path, _hash(path) or "missing")
    raise ValueError("The installation settings are not damaged.")


def plan_repair_decisions(env: Env, args: dict[str, Any]) -> Repair:
    root = _vault(env)
    if not repair.decisions_damaged(root):
        raise ValueError("The onboarding decisions are not damaged.")
    path = root / choices.DECISIONS
    return Repair("decisions", path, _hash(path) or "missing", root)


def apply_repair(env: Env, selected: Repair) -> dict[str, Any]:
    if selected.kind == "settings":
        repair.settings(env)
    elif selected.root is not None:
        repair.decisions(selected.root)
    return {
        "status": "completed",
        "applied": True,
        "next_action": "Run `unibrain manage_status` for the next step.",
    }
