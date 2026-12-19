"""Type vocabulary: what kinds of notes exist and what each must contain.

Each note type is one YAML file (``_brain/types/<type>.yaml`` in a vault). The registry loads
them, checks every file against the format below, and refuses to load if anything is wrong,
naming the file, the field and the fix. Nothing about a type is hard-coded in Python except the
**universal fields** that every note shares.

Type file format (every key is checked; unknown keys are errors, with a "did you mean"):

.. code-block:: yaml

    type: task                  # must match the file name
    version: 1                  # bump when the fields change; add a migration step
    layer: memory               # memory | model | agency
    description: One thing to do.
    folder: "09 Tasks"          # where notes of this type live
    filename: "{title}"         # placeholders: {title} {date} {time} {year}
    sensitivity_default: personal   # public | personal | confidential | secret
    singleton: false            # true: at most one note of this type (profile, constitution)
    seat: false                 # true: part of the owner's seat; AI writes never apply
    extra_fields: warn          # allow | warn | forbid: fields not declared below
    fields:
      due: {kind: date}
      priority: {kind: enum, values: [low, normal, high], default: normal}
      project: {kind: relation, relation: part_of, targets: [project]}
    states: [todo, doing, done, dropped]
    initial: todo
    transitions:
      todo->doing: {}
      "*->dropped": {requires: [reason]}
    sections: [Details, Notes]
    policy: {delete: review}    # per operation: apply | review
    migrations:                 # one step per version increase
      - {from: 1, to: 2, rename: {old: new}, drop: [x], set_default: {y: 1},
         map_values: {priority: {urgent: high}}}
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

# ---------------------------------------------------------------------------------- vocabulary


class Layer(Enum):
    """I1: memory (what you know), model (how you think), agency (what may act for you)."""

    MEMORY = "memory"
    MODEL = "model"
    AGENCY = "agency"


class Sensitivity(Enum):
    PUBLIC = "public"
    PERSONAL = "personal"
    CONFIDENTIAL = "confidential"
    SECRET = "secret"


class PolicyAction(Enum):
    APPLY = "apply"
    REVIEW = "review"

    @classmethod
    def _missing_(cls, value: object) -> PolicyAction | None:
        return cls.REVIEW if value == "owner_only" else None


class ExtraFields(Enum):
    ALLOW = "allow"
    WARN = "warn"
    FORBID = "forbid"


class Kind(Enum):
    TEXT = "text"
    INTEGER = "integer"
    NUMBER = "number"
    BOOLEAN = "boolean"
    DATE = "date"
    DATETIME = "datetime"
    ENUM = "enum"
    RELATION = "relation"
    URL = "url"
    MAP = "map"


OPERATIONS = ("create", "update_field", "update_section", "append", "link", "transition", "delete")
FILENAME_PLACEHOLDERS = ("title", "date", "time", "year")

# What applies at once and what waits for review, by layer.
DEFAULT_POLICY: dict[Layer, dict[str, PolicyAction]] = {
    Layer.MEMORY: {op: PolicyAction.APPLY for op in OPERATIONS} | {"delete": PolicyAction.REVIEW},
    Layer.MODEL: {op: PolicyAction.REVIEW for op in OPERATIONS},
    Layer.AGENCY: {op: PolicyAction.REVIEW for op in OPERATIONS},
}

_TYPE_NAME = re.compile(r"^[a-z][a-z0-9_-]*$")
_FIELD_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_PLACEHOLDER = re.compile(r"\{([^{}]*)\}")

# ---------------------------------------------------------------------------------- specs


@dataclass(frozen=True)
class FieldSpec:
    name: str
    kind: Kind
    required: bool = False
    list: bool = False
    description: str = ""
    values: tuple[str, ...] = ()  # enum
    minimum: float | None = None  # integer, number
    maximum: float | None = None
    max_length: int | None = None  # text
    pattern: str | None = None  # text
    min_items: int | None = None  # list
    max_items: int | None = None
    relation: str | None = None  # relation
    targets: tuple[str, ...] = ()  # relation: type names, or "*"
    default: Any = None


@dataclass(frozen=True)
class Transition:
    source: str  # a state or "*"
    target: str
    requires: tuple[str, ...] = ()


@dataclass(frozen=True)
class MigrationStep:
    from_version: int
    to_version: int
    rename: Mapping[str, str] = field(default_factory=dict)
    drop: tuple[str, ...] = ()
    set_default: Mapping[str, Any] = field(default_factory=dict)
    map_values: Mapping[str, Mapping[Any, Any]] = field(default_factory=dict)


@dataclass(frozen=True)
class TypeDef:
    name: str
    version: int
    layer: Layer
    description: str
    folder: str
    filename: str
    sensitivity_default: Sensitivity
    singleton: bool
    extra_fields: ExtraFields
    fields: Mapping[str, FieldSpec]
    states: tuple[str, ...]
    initial: str | None
    transitions: tuple[Transition, ...]
    sections: tuple[str, ...]
    policy: Mapping[str, PolicyAction]
    migrations: tuple[MigrationStep, ...]
    source_file: str = ""
    strict_sections: bool = False
    seat: bool = False  # the owner's seat: what only the owner decides
    confirmation_ops: frozenset[str] = frozenset()

    @property
    def stateful(self) -> bool:
        return bool(self.states)

    def relation_field(self, name: str) -> str:
        """Prefer exact field names. Resolve a relation label only when unambiguous."""
        if name in self.fields:
            return name
        matches = [
            key
            for key, spec in self.fields.items()
            if spec.kind is Kind.RELATION and spec.relation == name
        ]
        return matches[0] if len(matches) == 1 else name

    def all_fields(self) -> dict[str, FieldSpec]:
        """Universal fields plus this type's own, with `status` for stateful types."""
        combined = dict(UNIVERSAL_FIELDS)
        if self.stateful:
            combined["status"] = FieldSpec(
                "status", Kind.ENUM, values=self.states, description="Current state"
            )
        combined.update(self.fields)
        return combined

    def transition(self, source: str, target: str) -> Transition | None:
        for item in self.transitions:
            if item.target == target and item.source in (source, "*"):
                return item
        return None


# Fields every note may have. `id`, `type` and `created` are required once a note is stored;
# the engine fills them in when it writes a new note.
CAPTURE_EXCERPT = "capture_excerpt"
MAX_CAPTURE_TEXT = 16_000
UNIVERSAL_FIELDS: dict[str, FieldSpec] = {
    spec.name: spec
    for spec in (
        FieldSpec("id", Kind.TEXT, description="Stable ID (ULID), set by the engine"),
        FieldSpec("type", Kind.TEXT, description="The note type"),
        FieldSpec("title", Kind.TEXT, max_length=200, description="The note's name"),
        FieldSpec("created", Kind.DATETIME, description="When the note was created"),
        FieldSpec("updated", Kind.DATETIME, description="When the note last changed"),
        FieldSpec("summary_hint", Kind.TEXT, max_length=300, description="One-line hint"),
        FieldSpec(
            "sensitivity",
            Kind.ENUM,
            values=tuple(s.value for s in Sensitivity),
            description="Who may see it",
        ),
        FieldSpec(
            "source",
            Kind.TEXT,
            pattern=r"^(owner|ai:[\w.-]+|import:[\w.-]+)$",
            description="Who wrote it: owner, ai:<client> or import:<name>",
        ),
        FieldSpec("type_version", Kind.INTEGER, minimum=1, description="Type version used"),
        FieldSpec(
            CAPTURE_EXCERPT,
            Kind.TEXT,
            max_length=MAX_CAPTURE_TEXT,
            description="Exact wording from the text supplied to capture",
        ),
        FieldSpec("valid_from", Kind.DATE, description="When this became true (I4)"),
        FieldSpec("valid_to", Kind.DATE, description="When this stopped being true (I4)"),
        FieldSpec("use_limits", Kind.MAP, description="Purposes it may not be used for (I8)"),
        FieldSpec("encrypted", Kind.BOOLEAN, description="Protect a new confidential note at rest"),
        FieldSpec("meta", Kind.MAP, description="State of mind when written"),
        FieldSpec(
            "evidence_refs",
            Kind.TEXT,
            list=True,
            max_items=20,
            max_length=600,
            description="Non-sensitive citations supporting this record",
        ),
        FieldSpec("tags", Kind.TEXT, list=True, description="Obsidian tags"),
        FieldSpec("aliases", Kind.TEXT, list=True, description="Obsidian aliases"),
        FieldSpec("cssclasses", Kind.TEXT, list=True, description="Obsidian CSS classes"),
    )
}
REQUIRED_WHEN_STORED = ("id", "type", "created")
META_KEYS = ("state", "confidence", "motive", "energy")
USE_LIMIT_KEYS = ("not_for", "only_for")
