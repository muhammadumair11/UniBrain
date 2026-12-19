"""Plan a reset by scope: cache, settings, onboarding, vault, everything, or delete."""

import json
from pathlib import Path

from brain.kernel.blocks.paths import plain_files
from brain.kernel.notes.catalog import Catalog
from brain.kernel.notes.note import Note
from brain.onboarding import choices, vault
from brain.onboarding.management.cleanup import attachment_plan
from brain.onboarding.management.core import (
    COPIES,
    FULL_RESET_SCOPES,
    SCOPES,
    SETTINGS,
    TRANSIENT,
    Plan,
    _digest,
    _ephemeral,
    _inventory,
    _put,
    _safe,
    journal_path,
)
from brain.onboarding.setup import local


def _refresh_temporary_cleanup(selected: Plan) -> None:
    """Capture current temporary files after the owner service has been stopped."""
    root = selected.root
    if (
        root is None
        or not root.is_dir()
        or selected.scope in {"cache", "disconnect", "delete-attachments"}
    ):
        return
    for path in plain_files(root):
        if _ephemeral(selected, path):
            _put(selected, path, None)


_PROTECTED_TYPES = frozenset({"profile", "value", "aspiration", "constitution", "role", "secret"})


def _add_scope_notices(result: Plan, scope: str) -> None:
    if scope not in {"cache", "disconnect"}:
        result.notices.append("Temporary service files are cleared after local approvals stop.")
    if scope in FULL_RESET_SCOPES:
        result.notices.append(
            "Obsidian's saved window layout is cleared too, including automatic "
            "layout updates made while you review this reset."
        )
        result.notices.append(
            "Decided through an AI client, this also needs the owner's Confirm click in a "
            "private window, and UniBrain first makes an encrypted backup next to the vault "
            "(password typed there) unless the decision says 'without backup'."
        )


def _protected_records(root: Path) -> set[str]:
    """Records a content reset keeps: identity, seat and AI-boundary notes."""
    protected = set()
    for entry in Catalog.scan(root).notes():
        if entry.type in _PROTECTED_TYPES:
            protected.add(entry.path)
        elif entry.type == "note":
            fields = Note.parse((root / entry.path).read_text(encoding="utf-8")).fields()
            tags = fields.get("tags") or []
            if isinstance(tags, str):
                tags = [tags]
            if "ai-boundaries" in tags:
                protected.add(entry.path)
    return protected


def _removes(scope: str, name: str) -> bool:
    """Whether a reset of this scope removes the vault file ``name``."""
    if scope == "cache":
        return name.startswith(("_brain/index/", "_brain/meaning/"))
    if scope == "content":
        return name.startswith(
            tuple(f"{folder}/" for folder in vault.FOLDERS if folder not in {"01 Me", "12 Agency"})
            + TRANSIENT
            + COPIES
        )
    if scope == "settings":
        return name in SETTINGS or name.startswith(TRANSIENT)
    if scope == "onboarding":
        return name.startswith(("_brain/onboarding/", *TRANSIENT))
    return scope in {"vault", "everything", "delete"}


def _restore_template(result: Plan, root: Path, scope: str, template: dict[str, bytes]) -> None:
    if scope == "vault":
        for name, value in template.items():
            _put(result, root / name, value)
        _put(
            result,
            root / vault.MANIFEST,
            (
                json.dumps({"version": 1, "files": {n: _digest(v) for n, v in template.items()}})
                + "\n"
            ).encode(),
        )
    elif scope in {"settings", "onboarding"}:
        # The gate must recheck configuration and owner finish after the reset.
        _put(result, root / choices.DECISIONS, b"{}\n")
        if scope == "onboarding":
            _put(
                result,
                root / "_brain/onboarding/recipe.md",
                template["_brain/onboarding/recipe.md"],
            )


def _vault_changes(result: Plan, root: Path, scope: str, inventory: dict[str, str]) -> None:
    # Validate the manifest and all paths even for selective removals.
    vault.reset_plan(root, vault.TEMPLATE_ROOT)
    template = vault._template_files(vault.TEMPLATE_ROOT)
    protected: set[str] = set()
    if scope == "content":
        protected = _protected_records(root)
        result.notices.append(
            "Configuration is kept. Onboarding may reopen if removed optional "
            "records were its only supporting answers."
        )
    for name in inventory:
        if _removes(scope, name) and name not in protected:
            _put(result, root / name, None)
    _restore_template(result, root, scope, template)
    # Runtime data is invalidated for operations that change configuration or records.
    if scope != "cache":
        for p in plain_files(root):
            if p.relative_to(root).as_posix().startswith("_brain/runtime/"):
                _put(result, p, None)


def _external_changes(result: Plan, root: Path | None, scope: str) -> None:
    if scope in {"everything", "disconnect", "delete"}:
        if scope != "delete":
            from brain.onboarding.integration_cleanup import prepare

            for path, replacement in prepare(root).items():
                _put(result, path, replacement)
        _put(result, local.config_path(), None)


def _keeps(scope: str) -> list[str]:
    return {
        "content": [
            "Profile and seat records in 01 Me and 12 Agency",
            "Settings, master password and secrets",
            "Vault location; external backups (local change history is removed)",
        ],
        "vault": ["Vault folder and installation binding", "External client configuration"],
        "cache": ["All notes, attachments, settings, credentials and history"],
        "settings": [
            "Notes, attachments, master password and secrets",
            "History and existing personal answers",
        ],
        "onboarding": [
            "Existing notes and personal answers for review",
            "Settings, passwords and attachments",
        ],
        "disconnect": [
            "Vault and all notes",
            "Source code, dependencies and unrelated client settings",
        ],
        "everything": [
            "Source code and dependencies",
            "External backups and unrelated client settings",
        ],
        "delete": ["Source code, external client configuration and external backups"],
    }[scope]


def plan(scope: str) -> Plan:
    if scope.startswith("attachments:"):
        return attachment_plan(json.loads(scope.removeprefix("attachments:")))
    if scope not in SCOPES:
        raise ValueError("Choose a supported reset scope.")
    if journal_path().exists():
        raise ValueError("Recover the interrupted management operation first.")
    root = local.bound_vault()
    if root:
        root = _safe(root)
    if scope not in {"everything", "disconnect"} and (
        root is None or not (root / vault.MANIFEST).is_file()
    ):
        raise ValueError("The configured vault is missing. Locate, recreate or disconnect it.")
    inventory = _inventory(root) if root else {}
    result = Plan(scope, root, inventory)
    _add_scope_notices(result, scope)
    if root and root.exists() and scope != "disconnect":
        _vault_changes(result, root, scope, inventory)
    _external_changes(result, root, scope)
    result.keeps = _keeps(scope)
    return result
