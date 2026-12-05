"""Validated configuration changes, always queued for owner review when requested by AI."""

import json
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from brain.agency import dial, policy
from brain.core import fileio
from brain.history.changelog import FileChange
from brain.self.safeguards import FEATURES

# Options and effects are engine-owned, never supplied by the proposing assistant.
SPECS: dict[str, dict[str, tuple[list[Any], str]]] = {
    "autonomy": {
        "level": (["field", "review"], "Controls automatic routine work or asking in chat.")
    },
    "dial": {
        "mode": (list(dial.MODES), "Controls retrieval focus and exploration."),
        "critic": (list(dial.CRITIC), "Controls how directly the assistant challenges reasoning."),
        "disagree": (list(dial.DISAGREE), "Controls when the assistant should disagree."),
    },
    "privacy": {
        "profile": (
            ["open", "standard", "strict"],
            "Strict blocks AI confidential unlocks and sharing, and reviews person changes; "
            "open and standard currently differ only in guidance.",
        )
    },
    "self": {
        key: ([True, False], f"Enables or disables the {key} reflection feature.")
        for key in FEATURES
    },
    "history": {
        "allow_ai_commit": (
            [True, False],
            "Allows AI local history checkpoints; initialization requires chat confirmation.",
        )
    },
}
PATHS = {name: f"_brain/{name}.yaml" for name in (*SPECS, "delegation", "permissions")}


def validate(name: str, values: dict[str, Any]) -> None:
    if name == "permissions":
        from brain.agency.permissions import validate as validate_permissions

        validate_permissions(values)
        return
    if name == "delegation":
        if values.keys() - {"promotion_after", "areas"}:
            raise ValueError("Unknown delegation setting.")
        threshold = values.get("promotion_after", 5)
        if type(threshold) is not int or threshold < 1:
            raise ValueError("promotion_after must be a positive integer.")
        policy.area_levels(values.get("areas", {}))
        return
    if name not in SPECS or values.keys() - SPECS[name].keys():
        raise ValueError("Unknown configuration setting.")
    for key, value in values.items():
        options = SPECS[name][key][0]
        if not any(type(value) is type(option) and value == option for option in options):
            raise ValueError(f"Invalid {name}.{key}; choose one of {options}.")


def changes(root: Path, choices: dict[str, Any]) -> list[FileChange]:
    if not choices or choices.keys() - PATHS.keys():
        raise ValueError(
            "Choose supported settings, including permissions; see configuration options."
        )
    files = []
    for name, patch in choices.items():
        if not isinstance(patch, dict) or not patch:
            raise ValueError("Each configuration choice must be a nonempty mapping.")
        validate(name, patch)
        path = PATHS[name]
        raw = fileio.read_text(root, path)
        current = policy.settings(root, name)
        updated = {**current, **patch}
        if name == "delegation" and "areas" in patch:
            areas = dict(current.get("areas", {}))
            for area, operations in patch["areas"].items():
                areas[area] = {**areas.get(area, {}), **operations}
            updated["areas"] = areas
        validate(name, updated)
        files.append(
            FileChange(path, raw, json.dumps(updated, ensure_ascii=False, indent=2) + "\n")
        )
    return files


def validate_files(files: list[FileChange]) -> None:
    if not files or len({f.path for f in files}) != len(files):
        raise ValueError("Configuration proposals need unique supported targets.")
    for item in files:
        name = next((name for name, path in PATHS.items() if path == item.path), None)
        if name is None or item.after is None:
            raise ValueError("Unsupported configuration target.")
        values = YAML(typ="safe").load(item.after)
        if not isinstance(values, dict):
            raise ValueError("Configuration must be a mapping.")
        validate(name, values)


def confirm_onboarding(root: Path, files: list[FileChange], *, by: str = "owner") -> None:
    from brain.onboarding import gate

    if not (root / "_brain/manifest.json").is_file():
        return
    for item in files:
        if item.path in {PATHS["dial"], PATHS["privacy"]}:
            gate.save_decision(root, f"file:{item.path}", "confirmed", by=by)
        elif item.path == PATHS["self"]:
            values = policy.settings(root, "self")
            if all(type(values.get(key)) is bool for key in FEATURES):
                gate.save_decision(root, "self setup:choices", "confirmed", by=by)


def validate_authority(root: Path, files: list[FileChange]) -> None:
    """Revalidate authority records at proposal time and again at approval."""
    from brain.core.note import Note
    from brain.core.validate import errors
    from brain.core.validate import validate as validate_record
    from brain.interfaces.registry import load_registry

    registry = load_registry(root)
    for item in files:
        if item.path == "_brain/permissions.yaml" and item.after is not None:
            from brain.agency.grants import validate_references

            before = YAML(typ="safe").load(item.before or "{}") or {}
            after = YAML(typ="safe").load(item.after) or {}
            validate("permissions", after)
            validate_references(root, before, after)
        if not item.path.endswith(".md") or item.after is None:
            continue
        fields = Note.parse(item.after).fields()
        if fields.get("type") not in {"constitution", "role"}:
            continue
        issues = errors(validate_record(fields, registry))
        if issues:
            raise ValueError("Invalid authority record: " + "; ".join(i.message for i in issues))
        if fields["type"] == "role":
            policy.area_levels(fields.get("delegation", {}))
        else:
            rules = fields.get("policy_rules", {})
            if not isinstance(rules, dict):
                raise ValueError("Constitution policy_rules must be a mapping.")
            for key, rule in rules.items():
                if (
                    not isinstance(key, str)
                    or not isinstance(rule, dict)
                    or not isinstance(rule.get("clause"), str)
                    or not rule["clause"].strip()
                    or not isinstance(rule.get("operation"), str)
                    or rule.keys() - {"clause", "operation", "type", "area", "field", "actor"}
                    or not all(isinstance(value, str) for value in rule.values())
                    or rule.get("actor", "ai") not in {"ai", "owner", "all"}
                ):
                    raise ValueError("Invalid constitution policy rule.")


def contract() -> dict[str, Any]:
    """Runtime guidance also reaches clients using older installed workflow text."""
    return {
        "version": 1,
        "settings": list(PATHS),
        "options_command": "configuration options",
        "propose_command": "configuration propose",
        "display": "Show review.table_markdown unchanged, plus proposal_id, reason and status.",
        "approval": "Ask in chat; apply only after exact client-attested confirmation.",
        "onboarding": "Approved dial/privacy/reflection proposals confirm their setup items; "
        "collect all nine reflection choices in one proposal. Finish can be confirmed in chat.",
        "client_connections": "clients propose CLIENT",
        "authority_records": "Constitution and role edits are proposals through typed write tools.",
    }
