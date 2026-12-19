"""Checking a note's fields against its type.

`validate` returns a list of issues and never raises for bad input. Every issue says what is
wrong **and how to fix it**, in words a person or a small AI model can act on.

Two stages:

* ``Stage.INPUT``: fields an AI or a person hands to the engine for a new note. The engine adds
  ``id``, ``type_version``, ``created`` and the initial ``status`` itself, so those may
  be missing.
* ``Stage.STORED``: a note already in the vault. Everything required must be there.

Empty Obsidian properties (``key:`` with nothing after it) count as absent, not as errors.
Fields the type doesn't declare are reported as warnings by default, because the owner may add
their own properties in Obsidian; a type can choose ``extra_fields: forbid``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from brain.kernel.notes.ids import is_valid_id
from brain.kernel.types import (
    META_KEYS,
    REQUIRED_WHEN_STORED,
    USE_LIMIT_KEYS,
    ExtraFields,
    FieldSpec,
    Registry,
    TypeDef,
    did_you_mean,
)
from brain.kernel.types.values import (
    _absent,
    _example,
    _fix_for,
    check_value,
    date_value,
)
from brain.kernel.validation.citations import private_path
from brain.kernel.validation.issues import (
    Issue,
    Severity,
    Stage,
)


def validate(
    fields: Mapping[str, Any], registry: Registry, *, stage: Stage = Stage.STORED
) -> list[Issue]:
    issues: list[Issue] = []
    type_name = fields.get("type")
    if _absent(type_name):
        return [
            Issue(
                Severity.ERROR,
                "missing-type",
                "type",
                "the note has no type",
                f"add 'type:' with one of: {', '.join(registry.names())}",
            )
        ]
    if not isinstance(type_name, str) or type_name not in registry:
        return [
            Issue(
                Severity.ERROR,
                "unknown-type",
                "type",
                f"type {type_name!r} does not exist",
                did_you_mean(str(type_name), set(registry.names())),
            )
        ]
    typedef = registry[type_name]
    declared = typedef.all_fields()

    if stage is Stage.STORED:
        issues += _check_stored(fields, typedef, declared)

    note_id = fields.get("id")
    if not _absent(note_id) and not is_valid_id(note_id):
        issues.append(
            Issue(
                Severity.ERROR,
                "invalid-id",
                "id",
                f"id {note_id!r} is not a valid ID",
                "remove it and let the engine assign one ('unibrain check --fix ids')",
            )
        )

    issues += _check_declared(fields, declared)
    refs = fields.get("evidence_refs")
    if isinstance(refs, list) and any(isinstance(x, str) and private_path(x) for x in refs):
        issues.append(
            Issue(
                Severity.ERROR,
                "private-path",
                "evidence_refs",
                "A citation contains a local path.",
                "Use a short label or public URL.",
            )
        )
    issues += _check_structured(fields)
    issues += _check_order(fields)
    issues += _check_extra(fields, typedef, declared)
    return sorted(issues, key=lambda issue: (issue.severity.value, issue.field or "", issue.code))


def _check_stored(
    fields: Mapping[str, Any], typedef: TypeDef, declared: Mapping[str, FieldSpec]
) -> list[Issue]:
    """Fields every note in the vault must have."""
    issues: list[Issue] = []
    for name in REQUIRED_WHEN_STORED:
        if _absent(fields.get(name)):
            fix = (
                (
                    "the engine adds it when it writes a note; for a note made by hand, run "
                    "'unibrain check --fix ids'"
                )
                if name == "id"
                else f"add {name}: {_example(declared[name])}"
            )
            issues.append(Issue(Severity.ERROR, "missing-field", name, f"'{name}' is missing", fix))
    if typedef.stateful and _absent(fields.get("status")):
        issues.append(
            Issue(
                Severity.ERROR,
                "missing-field",
                "status",
                "'status' is missing",
                f"add status: {typedef.initial}",
            )
        )
    return issues


def _check_declared(fields: Mapping[str, Any], declared: Mapping[str, FieldSpec]) -> list[Issue]:
    """Required and well-formed values for each field the type declares."""
    issues: list[Issue] = []
    for name, spec in declared.items():
        value = fields.get(name)
        if _absent(value):
            if spec.required:
                issues.append(
                    Issue(
                        Severity.ERROR,
                        "missing-field",
                        name,
                        f"'{name}' is required",
                        f"add {name}: {_example(spec)}"
                        + (f" ({spec.description})" if spec.description else ""),
                    )
                )
            continue
        if name in ("id", "type"):
            continue
        for problem in check_value(spec, value):
            issues.append(
                Issue(Severity.ERROR, "invalid-value", name, f"'{name}' {problem}", _fix_for(spec))
            )
    return issues


def _check_structured(fields: Mapping[str, Any]) -> list[Issue]:
    issues: list[Issue] = []
    meta = fields.get("meta")
    if isinstance(meta, Mapping):
        for key in meta:
            if key not in META_KEYS:
                issues.append(
                    Issue(
                        Severity.ERROR,
                        "invalid-value",
                        "meta",
                        f"meta has unknown key '{key}'",
                        f"use only: {', '.join(META_KEYS)}",
                    )
                )
        confidence = meta.get("confidence")
        if confidence is not None and (
            isinstance(confidence, bool)
            or not isinstance(confidence, int | float)
            or not 0 <= confidence <= 1
        ):
            issues.append(
                Issue(
                    Severity.ERROR,
                    "invalid-value",
                    "meta",
                    "meta.confidence must be 0 to 1",
                    "write it as a fraction, for example confidence: 0.6",
                )
            )
        energy = meta.get("energy")
        if energy is not None and (
            isinstance(energy, bool) or not isinstance(energy, int) or not 1 <= energy <= 5
        ):
            issues.append(
                Issue(
                    Severity.ERROR,
                    "invalid-value",
                    "meta",
                    "meta.energy must be 1 to 5",
                    "use a whole number from 1 (drained) to 5 (energised)",
                )
            )
    limits = fields.get("use_limits")
    if isinstance(limits, Mapping):
        for key, value in limits.items():
            if key not in USE_LIMIT_KEYS:
                issues.append(
                    Issue(
                        Severity.ERROR,
                        "invalid-value",
                        "use_limits",
                        f"use_limits has unknown key '{key}'",
                        f"use only: {', '.join(USE_LIMIT_KEYS)}",
                    )
                )
            elif not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                issues.append(
                    Issue(
                        Severity.ERROR,
                        "invalid-value",
                        "use_limits",
                        f"use_limits.{key} must be a list of purposes",
                        f"for example {key}: [career-filtering]",
                    )
                )
    return issues


def _check_order(fields: Mapping[str, Any]) -> list[Issue]:
    issues = []
    for earlier, later, severity in (
        ("valid_from", "valid_to", Severity.ERROR),
        ("created", "updated", Severity.WARNING),
    ):
        start, end = date_value(fields.get(earlier)), date_value(fields.get(later))
        if start is not None and end is not None and end < start:
            issues.append(
                Issue(
                    severity,
                    "date-order",
                    later,
                    f"'{later}' ({end}) is before '{earlier}' ({start})",
                    f"check both dates; {later} should be on or after {earlier}",
                )
            )
    return issues


def _check_extra(
    fields: Mapping[str, Any], typedef: TypeDef, declared: Mapping[str, FieldSpec]
) -> list[Issue]:
    if typedef.extra_fields is ExtraFields.ALLOW:
        return []
    severity = Severity.ERROR if typedef.extra_fields is ExtraFields.FORBID else Severity.WARNING
    issues = []
    for name in fields:
        if name not in declared:
            hint = did_you_mean(str(name), set(typedef.fields))
            fix = (
                f"{hint} If this is your own property, it's fine to keep"
                if severity is Severity.WARNING
                else f"remove it; {hint}"
            )
            issues.append(
                Issue(
                    severity,
                    "unknown-field",
                    str(name),
                    f"'{name}' is not a field of type '{typedef.name}'",
                    fix,
                )
            )
    return issues
