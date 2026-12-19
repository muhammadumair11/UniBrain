"""Owner-reviewed scoped automation. Usage is derived from committed history under lock."""

import datetime as dt
from pathlib import Path, PurePosixPath
from typing import Any

from brain.agency import permissions
from brain.history.changelog import FileChange, read_log
from brain.kernel.context import RequestContext
from brain.kernel.notes.note import Note

# How a sample must have been approved before it can unlock the rest of its task. One list for
# granting and for matching: the two drifted apart once ("local-owner" is kept for old logs).
SAMPLE_CHANNELS = frozenset({"direct-user", "chat-client-attested", "local-owner"})


def usage(root: Path, identifier: str) -> dict[str, int]:
    uses, files = 0, 0
    for change in read_log(root):
        if change.details.get("permission_grant") == identifier:
            uses += 1
            files += len(change.files)
    return {"uses": uses, "files": files}


def validate_references(root: Path, before: dict[str, Any], after: dict[str, Any]) -> None:
    """Reject unsupported new authority at proposal and approval, not just at first use."""
    from brain.history.changelog import find_change
    from brain.kernel.types import Layer
    from brain.kernel.types.resolve import load_registry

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
            from brain.agency.operation_store import load

            operation = load(root, grant["operation_id"], grant["actor"])
            if (
                grant.get("sample")
                and grant["sample"]["method_digest"] != operation["method_digest"]
            ):
                raise ValueError("The sample grant method must match the selected task's method.")
        if grant.get("sample"):
            reference = find_change(root, grant["sample"]["change_id"])
            if (
                reference is None
                or reference.details.get("approval_channel") not in SAMPLE_CHANNELS
            ):
                raise ValueError("Approve the sample before granting permission for its remainder.")


def match(
    root: Path,
    op: str,
    by: str,
    files: list[FileChange],
    details: dict[str, Any],
    context: RequestContext,
) -> dict[str, Any] | None:
    """Called inside the write lock, immediately before commit. Hard floors always win."""
    runtime = {
        "session_id": context.session_id,
        "task_id": context.task_id,
        "operation_id": context.operation_id,
        "method_digest": context.method_digest,
        "purpose": context.purpose,
    }
    if context.draft or context.paused:
        return None
    for grant in permissions.load(root).get("grants", []):
        if not _runtime_allows(root, grant, by, runtime):
            continue
        if not _change_allows(root, grant, op, files, details, runtime):
            continue
        used = usage(root, grant["id"])
        if used["uses"] >= grant["max_uses"] or used["files"] + len(files) > grant["max_files"]:
            continue
        return dict(grant)
    return None


def _runtime_allows(root: Path, grant: dict[str, Any], by: str, runtime: dict[str, Any]) -> bool:
    """The grant belongs to this client, is live and covers this session, task and operation."""
    if grant["actor"] != by or grant.get("paused"):
        return False
    if dt.datetime.now(dt.UTC) >= dt.datetime.fromisoformat(grant["expires_at"]):
        return False
    if grant["kind"] == "session" and grant["session_id"] != runtime.get("session_id"):
        return False
    if grant["kind"] == "task" and grant["task_id"] != runtime.get("task_id"):
        return False
    if grant.get("operation_id"):
        from brain.agency.operation_store import load

        if runtime.get("operation_id") != grant["operation_id"]:
            return False
        operation = load(root, grant["operation_id"], by)
        if operation["status"] != "active":
            return False
    return not grant.get("sample") or _sample_allows(root, grant["sample"], runtime)


def _sample_allows(root: Path, sample: dict[str, Any], runtime: dict[str, Any]) -> bool:
    """The approved sample still stands as written and this run uses its exact method."""
    from brain.history.changelog import find_change

    reference = find_change(root, sample["change_id"])
    if (
        reference is None
        or reference.details.get("approval_channel") not in SAMPLE_CHANNELS
        or runtime.get("method_digest") != sample["method_digest"]
    ):
        return False
    from brain.kernel.io import fileio

    return not any(fileio.read_text(root, f.path) != f.after for f in reference.files)


def _change_allows(
    root: Path,
    grant: dict[str, Any],
    op: str,
    files: list[FileChange],
    details: dict[str, Any],
    runtime: dict[str, Any],
) -> bool:
    """The change stays inside the grant's purposes, records, operations, fields and paths."""
    purpose = details.get("purpose", runtime.get("purpose"))
    if "purposes" in grant and purpose not in grant["purposes"]:
        return False
    if not _record_scopes(root, grant, files):
        return False
    if op not in grant["operations"]:
        return False
    if "fields" in grant and details.get("field") not in grant["fields"]:
        return False
    if not all(
        any(
            item.path == path or (path.endswith("/") and item.path.startswith(path))
            for path in grant["paths"]
        )
        for item in files
    ):
        return False
    if any(str(PurePosixPath(item.path)) != item.path for item in files):
        return False
    if any(Note.parse(item.after or "").get("type") not in grant["types"] for item in files):
        return False
    eligible, _ = permissions.chat_eligible(root, op, files, details, allowed_types=grant["types"])
    return eligible


def _record_scopes(root: Path, grant: dict[str, Any], files: list[FileChange]) -> bool:
    from brain.agency import policy
    from brain.kernel.notes.catalog import Catalog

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
