"""The shape of an owner's permission grant, checked before any grant is saved or used."""

import datetime as dt
from typing import Any

from brain.agency.operation_store import _path, fingerprint

SAFE_OPS = frozenset({"create", "capture", "append", "update_field", "update_section", "link"})
GRANT_FIELDS = frozenset(
    {
        "id",
        "actor",
        "kind",
        "types",
        "operations",
        "paths",
        "fields",
        "expires_at",
        "max_uses",
        "max_files",
        "session_id",
        "task_id",
        "paused",
        "areas",
        "projects",
        "purposes",
        "destinations",
        "sensitivity",
        "operation_id",
        "sample",
    }
)


def validate(grants: Any) -> None:
    if not isinstance(grants, list) or len(grants) > 100:
        raise ValueError("Use a list of at most 100 permission grants.")
    identifiers: set[Any] = set()
    for grant in grants:
        _check_identity(grant, identifiers)
        _check_scope(grant)
        _check_sample(grant)
        _check_targets(grant)


def _check_identity(grant: Any, identifiers: set[Any]) -> None:
    """Fields, ID, actor, kind, expiry and pause."""
    if not isinstance(grant, dict) or grant.keys() - GRANT_FIELDS:
        raise ValueError("Invalid grant fields.")
    for key in ("id", "actor", "kind", "expires_at"):
        if not isinstance(grant.get(key), str) or not grant[key]:
            raise ValueError(f"Grant needs {key}.")
    if grant["id"] in identifiers:
        raise ValueError("Grant IDs must be unique.")
    identifiers.add(grant["id"])
    if not grant["actor"].startswith("ai:"):
        raise ValueError("A grant names one specific AI client.")
    if grant["kind"] not in {"standing", "session", "task"}:
        raise ValueError("Choose standing, session or task scope.")
    for kind in ("session", "task"):
        key = kind + "_id"
        if grant["kind"] == kind and (not isinstance(grant.get(key), str) or not grant[key]):
            raise ValueError(f"{kind} scope needs {key}.")
    moment = dt.datetime.fromisoformat(grant["expires_at"])
    if moment.tzinfo is None:
        raise ValueError("Grant expiry needs a timezone.")
    if type(grant.get("paused", False)) is not bool:
        raise ValueError("Grant pause must be true or false.")


def _check_scope(grant: dict[str, Any]) -> None:
    """Areas, projects, purposes, destinations, sensitivity and the selected operation."""
    for key in ("areas", "projects", "purposes", "destinations"):
        if key in grant and (
            not isinstance(grant[key], list)
            or not grant[key]
            or any(not isinstance(v, str) or not v.strip() for v in grant[key])
        ):
            raise ValueError(f"{key} must be an explicit nonempty list.")
    if "destinations" in grant and grant["destinations"] != ["vault"]:
        raise ValueError("These grants authorize local vault writes only, not external tools.")
    if grant.get("sensitivity", "personal") not in {"public", "personal"}:
        raise ValueError("Automatic grants cannot authorize confidential or secret changes.")
    if "operation_id" in grant:
        _path(grant["operation_id"])


def _check_sample(grant: dict[str, Any]) -> None:
    if "sample" in grant:
        sample = grant["sample"]
        if (
            not isinstance(sample, dict)
            or not {"change_id", "method_digest"} <= sample.keys()
            or sample.keys() - {"change_id", "method_digest", "method"}
            or any(not isinstance(v, str) or not v for v in sample.values())
            or len(sample["method_digest"]) != 64
        ):
            raise ValueError("Sample grants need an approved change and exact method digest.")
        if "method" in sample and fingerprint(sample["method"]) != sample["method_digest"]:
            raise ValueError("The sample method does not match its reviewed digest.")


def _check_targets(grant: dict[str, Any]) -> None:
    """Types, operations, paths, limits and fields."""
    for key in ("types", "operations", "paths"):
        value = grant.get(key)
        if (
            not isinstance(value, list)
            or not value
            or any(not isinstance(item, str) or not item for item in value)
        ):
            raise ValueError(f"Grant needs explicit {key}.")
    if set(grant["operations"]) - SAFE_OPS:
        raise ValueError("Grant operations cannot include destructive or protected actions.")
    for path in grant["paths"]:
        parts = path.rstrip("/").split("/")
        if (
            "\\" in path
            or ":" in path
            or path.startswith("/")
            or any(not part or part.startswith((".", "_")) for part in parts)
        ):
            raise ValueError("Grant paths must be explicit vault-relative record paths.")
    for key in ("max_uses", "max_files"):
        if type(grant.get(key)) is not int or not 1 <= grant[key] <= 10000:
            raise ValueError(f"Grant needs {key} between 1 and 10000.")
    if "fields" in grant and (
        not isinstance(grant["fields"], list)
        or not grant["fields"]
        or any(not isinstance(f, str) for f in grant["fields"])
        or set(grant["operations"]) != {"update_field"}
    ):
        raise ValueError("Field-limited grants allow only explicit update_field operations.")
