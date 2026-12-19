"""Vault-owned roles, constitution clauses and delegation settings."""

from pathlib import Path
from typing import Any

from ruamel.yaml.error import YAMLError

from brain.kernel.access.purpose import denied
from brain.kernel.blocks.yaml_text import load_yaml
from brain.kernel.errors import BrainError
from brain.kernel.io import fileio
from brain.kernel.notes.catalog import Catalog
from brain.kernel.notes.links import property_links
from brain.kernel.notes.note import Note
from brain.kernel.types import OPERATIONS

ALIASES = {"rename": "update_field", "resolve": "transition", "capture": "create"}
ROLE_OPS = {
    "archivist": ("create", "update_field", "update_section", "append", "link"),
    "researcher": ("create", "append", "link"),
    "planner": ("create", "update_field", "append", "link", "transition"),
    "coach": ("create", "append"),
    "critic": ("create",),
    "guardian": (),
    "gardener": ("create", "update_field", "append", "link"),  # gardener permissions
}


class PolicyError(BrainError, ValueError):
    """An invalid owner policy or a refused operation."""

    code = "policy"
    fix = "Check the vault policy or ask its owner."


def settings(root: Path, name: str) -> dict[str, Any]:
    raw = fileio.read_text(root, f"_brain/{name}.yaml")
    try:
        loaded = load_yaml(raw) if raw is not None else None
    except YAMLError as exc:
        raise PolicyError(f"Check _brain/{name}.yaml for invalid YAML.") from exc
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise PolicyError(f"_brain/{name}.yaml must contain a mapping.")
    return loaded


def records(root: Path, catalog: Catalog, name: str) -> list[dict[str, Any]]:
    result = []
    for entry in catalog.notes():
        if entry.type != name:
            continue
        raw = fileio.read_text(root, entry.path)
        if raw is not None:
            result.append(Note.parse(raw).fields())
    return result


def public_claim(root: Path, catalog: Catalog, path: str) -> bool:
    entry = catalog.get(path)
    raw = fileio.read_text(root, path) if entry and entry.type == "claim" else None
    if raw is None:
        return False
    fields = Note.parse(raw).fields()
    return (
        not fields.get("encrypted")
        and fields.get("sensitivity", "personal") in ("public", "personal")
        and not denied(fields.get("use_limits"), None)
    )


def roles(root: Path, catalog: Catalog) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {
        name: {"allowed_ops": list(ops), "charter": name.capitalize()}
        for name, ops in ROLE_OPS.items()
    }
    seen = set()
    for fields in records(root, catalog, "role"):
        title = str(fields.get("title", "")).strip().casefold()
        if not title or title in seen:
            raise PolicyError("Every role needs a unique title.")
        seen.add(title)
        ops = fields.get("allowed_ops", [])
        cap = fields.get("delegation_level", 1)
        if not isinstance(ops, list) or any(op not in OPERATIONS for op in ops):
            raise PolicyError("A role has an invalid allowed_ops list.")
        if type(cap) is not int or not 1 <= cap <= 6:
            raise PolicyError("A role has an invalid delegation level.")
        result[title] = {
            "allowed_ops": ops,
            "charter": fields.get("charter", title),
            "delegation_level": cap,
            "delegation": area_levels(fields.get("delegation", {})),
            "sensitivity": fields.get("sensitivity", "personal"),
            "use_limits": fields.get("use_limits"),
        }
    return result


def selected_role(root: Path, catalog: Catalog, role: str) -> dict[str, Any]:
    found = roles(root, catalog).get(role)
    if found is None:
        raise PolicyError("Unknown role. Run brain roles to list the available roles.")
    return found


def visible_role(role: dict[str, Any], purpose: str | None) -> dict[str, Any]:
    if role.get("sensitivity") in {"confidential", "secret"} or denied(
        role.get("use_limits"), purpose
    ):
        return {}
    return {
        name: value for name, value in role.items() if name not in {"sensitivity", "use_limits"}
    }


def constitution_rules(root: Path, catalog: Catalog) -> dict[str, dict[str, str]]:
    notes = records(root, catalog, "constitution")
    if len(notes) > 1:
        raise PolicyError("The vault has multiple constitutions. Keep a single constitution.")
    clauses = notes[0].get("policy_rules", {}) if notes else {}
    if not isinstance(clauses, dict):
        raise PolicyError("Constitution policy_rules must map IDs to clauses.")
    for key, rule in clauses.items():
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
            raise PolicyError(f"Constitution rule {key!r} needs a clause and operation.")
    if notes and (
        notes[0].get("sensitivity") in ("confidential", "secret")
        or denied(notes[0].get("use_limits"), None)
    ):
        return {
            key: {**rule, "clause": "This operation is restricted by the vault constitution."}
            for key, rule in clauses.items()
        }
    return clauses


def red_line(
    clauses: dict[str, dict[str, str]],
    op: str,
    fields: dict[str, Any],
    areas: set[str],
    actor: str,
    field: str | None = None,
) -> str | None:
    """The first constitution clause this operation crosses, as a refusal message."""
    for key, rule in clauses.items():
        if (
            rule["operation"] in {op, "*"}
            and rule.get("actor", "ai") in {actor, "all"}
            and rule.get("type", fields.get("type")) == fields.get("type")
            and rule.get("field", field) == field
            and ("area" not in rule or rule["area"].casefold() in areas)
        ):
            return f"Constitution {key}: {rule['clause']}"
    return None


def check_red_lines(
    clauses: dict[str, dict[str, str]],
    op: str,
    fields: dict[str, Any],
    areas: set[str],
    actor: str,
    field: str | None = None,
) -> None:
    if (found := red_line(clauses, op, fields, areas, actor, field)) is not None:
        raise PolicyError(found)


def related(catalog: Catalog, fields: dict[str, Any], path: str, *names: str) -> set[str]:
    return {
        target
        for link in property_links({name: fields.get(name) for name in names})
        if (target := catalog.resolve(link, path).path) is not None
    }


def area_keys(root: Path, catalog: Catalog, fields: dict[str, Any], path: str) -> set[str]:
    paths = related(catalog, fields, path, "area")
    for project in related(catalog, fields, path, "project"):
        entry = catalog.get(project)
        raw = fileio.read_text(root, project) if entry and entry.type == "project" else None
        if raw is not None:
            paths.update(related(catalog, Note.parse(raw).fields(), project, "area"))
    keys = {
        entry.title.casefold()
        for path in paths
        if (entry := catalog.get(path)) is not None and entry.type == "area"
    }
    if fields.get("type") == "area" and isinstance(fields.get("title"), str):
        keys.add(fields["title"].casefold())
    return keys


def delegation(root: Path) -> tuple[int, dict[str, dict[str, int]]]:
    config = settings(root, "delegation")
    threshold = config.get("promotion_after", 5)
    levels = config.get("areas", {})
    if (
        config.keys() - {"promotion_after", "areas"}
        or type(threshold) is not int
        or threshold < 1
        or not isinstance(levels, dict)
    ):
        raise PolicyError("Delegation needs a positive promotion_after and an areas mapping.")
    return threshold, area_levels(levels)


def area_levels(levels: Any) -> dict[str, dict[str, int]]:
    if not isinstance(levels, dict):
        raise PolicyError("Delegation areas must contain an operation mapping.")
    found: dict[str, dict[str, int]] = {}
    for area, operations in levels.items():
        if (
            not isinstance(area, str)
            or not area.strip()
            or area.casefold() in found
            or not isinstance(operations, dict)
            or any(
                op not in (*OPERATIONS, "*") or type(level) is not int or not 1 <= level <= 6
                for op, level in operations.items()
            )
        ):
            raise PolicyError("Delegation areas must map operations to levels 1 through 6.")
        found[area.casefold()] = operations
    return found


def level_for(levels: dict[str, dict[str, int]], area: str, op: str) -> int | None:
    scoped = levels.get(area, {})
    default = levels.get("*", {})
    return scoped.get(op, scoped.get("*", default.get(op, default.get("*"))))
