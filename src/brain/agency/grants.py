"""Owner-reviewed scoped automation. Usage is derived from committed history under lock."""

import datetime as dt
from pathlib import Path, PurePosixPath
from typing import Any

from brain.agency import permissions
from brain.core.note import Note
from brain.history.changelog import FileChange, read_log


def validate(grants: Any) -> None:
    if not isinstance(grants, list) or len(grants) > 100:
        raise ValueError("Use a list of at most 100 permission grants.")
    identifiers = set()
    for grant in grants:
        if not isinstance(grant, dict) or grant.keys() - {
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
        }:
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
            from brain.agency.operations import _path

            _path(grant["operation_id"])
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
            if "method" in sample:
                from brain.agency.operations import fingerprint

                if fingerprint(sample["method"]) != sample["method_digest"]:
                    raise ValueError("The sample method does not match its reviewed digest.")
        for key in ("types", "operations", "paths"):
            value = grant.get(key)
            if (
                not isinstance(value, list)
                or not value
                or any(not isinstance(item, str) or not item for item in value)
            ):
                raise ValueError(f"Grant needs explicit {key}.")
        if set(grant["operations"]) - permissions.SAFE_OPS:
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


def usage(root: Path, identifier: str) -> dict[str, int]:
    uses, files = 0, 0
    for change in read_log(root):
        if change.details.get("permission_grant") == identifier:
            uses += 1
            files += len(change.files)
    return {"uses": uses, "files": files}


def validate_references(root: Path, before: dict[str, Any], after: dict[str, Any]) -> None:
    """Reject unsupported new authority at proposal and approval, not just at first use."""
    from brain.core.types import Layer
    from brain.history.changelog import find_change
    from brain.interfaces.registry import load_registry

    registry = load_registry(root)
    previous = {g["id"]: g for g in before.get("grants", [])}
    for grant in after.get("grants", []):
        if previous.get(grant["id"]) == grant or grant.get("paused"):
            continue
        for name in grant["types"]:
            definition = registry.types.get(name)
            if definition is None or definition.seat or definition.layer is not Layer.MEMORY:
                raise ValueError("Scoped automation supports ordinary memory record types only.")
        if grant.get("operation_id"):
            from brain.agency.operations import load

            operation = load(root, grant["operation_id"], grant["actor"])
            if (
                grant.get("sample")
                and grant["sample"]["method_digest"] != operation["method_digest"]
            ):
                raise ValueError("The sample grant method must match the selected task's method.")
        if grant.get("sample"):
            reference = find_change(root, grant["sample"]["change_id"])
            if reference is None or reference.details.get("approval_channel") not in {
                "local-owner",
                "direct-user",
                "chat-client-attested",
            }:
                raise ValueError("Approve the sample before granting permission for its remainder.")


def match(
    root: Path, op: str, by: str, files: list[FileChange], details: dict[str, Any]
) -> dict[str, Any] | None:
    """Called inside the write lock, immediately before commit. Hard floors always win."""
    runtime = permissions.RUNTIME.get() or {}
    if runtime.get("draft") or runtime.get("paused"):
        return None
    for grant in permissions.load(root).get("grants", []):
        if grant["actor"] != by or grant.get("paused"):
            continue
        if dt.datetime.now(dt.UTC) >= dt.datetime.fromisoformat(grant["expires_at"]):
            continue
        if grant["kind"] == "session" and grant["session_id"] != runtime.get("session_id"):
            continue
        if grant["kind"] == "task" and grant["task_id"] != runtime.get("task_id"):
            continue
        if grant.get("operation_id"):
            from brain.agency.operations import load

            if runtime.get("operation_id") != grant["operation_id"]:
                continue
            operation = load(root, grant["operation_id"], by)
            if operation["status"] != "active":
                continue
        if grant.get("sample"):
            from brain.history.changelog import find_change

            sample = grant["sample"]
            reference = find_change(root, sample["change_id"])
            if (
                reference is None
                or reference.details.get("approval_channel")
                not in {"local-owner", "chat-client-attested"}
                or runtime.get("method_digest") != sample["method_digest"]
            ):
                continue
            from brain.core import fileio

            if any(fileio.read_text(root, f.path) != f.after for f in reference.files):
                continue
        purpose = details.get("purpose", runtime.get("purpose"))
        if "purposes" in grant and purpose not in grant["purposes"]:
            continue
        if not _record_scopes(root, grant, files):
            continue
        if op not in grant["operations"]:
            continue
        if "fields" in grant and details.get("field") not in grant["fields"]:
            continue
        if not all(
            any(
                item.path == path or (path.endswith("/") and item.path.startswith(path))
                for path in grant["paths"]
            )
            for item in files
        ):
            continue
        if any(str(PurePosixPath(item.path)) != item.path for item in files):
            continue
        if any(Note.parse(item.after or "").get("type") not in grant["types"] for item in files):
            continue
        eligible, _ = permissions.chat_eligible(
            root, op, files, details, allowed_types=grant["types"]
        )
        if not eligible:
            continue
        used = usage(root, grant["id"])
        if used["uses"] >= grant["max_uses"] or used["files"] + len(files) > grant["max_files"]:
            continue
        return dict(grant)
    return None


def _record_scopes(root: Path, grant: dict[str, Any], files: list[FileChange]) -> bool:
    from brain.agency import policy
    from brain.core.catalog import Catalog

    catalog = Catalog.scan(root) if grant.get("areas") or grant.get("projects") else None
    for item in files:
        for text in (item.before, item.after):
            if text is None:
                continue
            fields = Note.parse(text).fields()
            if (
                grant.get("sensitivity") == "public"
                and fields.get("sensitivity", "personal") != "public"
            ):
                return False
            if "areas" in grant:
                assert catalog is not None
                areas = policy.area_keys(root, catalog, fields, item.path)
                if not areas or not areas <= {a.casefold() for a in grant["areas"]}:
                    return False
            if "projects" in grant:
                assert catalog is not None
                projects = policy.related(catalog, fields, item.path, "project")
                if not projects or not projects <= set(grant["projects"]):
                    return False
    return True
