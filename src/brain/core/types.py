"""The type registry: what kinds of notes exist and what each must contain.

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

import difflib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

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
        FieldSpec("tags", Kind.TEXT, list=True, description="Obsidian tags"),
        FieldSpec("aliases", Kind.TEXT, list=True, description="Obsidian aliases"),
        FieldSpec("cssclasses", Kind.TEXT, list=True, description="Obsidian CSS classes"),
    )
}
REQUIRED_WHEN_STORED = ("id", "type", "created")
META_KEYS = ("state", "confidence", "motive", "energy")
USE_LIMIT_KEYS = ("not_for", "only_for")

# ---------------------------------------------------------------------------------- errors


@dataclass(frozen=True)
class DefinitionProblem:
    file: str
    where: str  # dotted path inside the file, e.g. "fields.due.kind"
    message: str
    fix: str

    def __str__(self) -> str:
        return f"{self.file}: {self.where}: {self.message}. Fix: {self.fix}"


class TypeRegistryError(ValueError):
    def __init__(self, problems: Sequence[DefinitionProblem]) -> None:
        self.problems = list(problems)
        lines = "\n".join(f"  - {problem}" for problem in self.problems)
        super().__init__(f"{len(self.problems)} problem(s) in type files:\n{lines}")


# ---------------------------------------------------------------------------------- registry


class Registry:
    def __init__(self, types: Mapping[str, TypeDef]) -> None:
        self.types = dict(sorted(types.items()))

    def __contains__(self, name: object) -> bool:
        return name in self.types

    def __getitem__(self, name: str) -> TypeDef:
        return self.types[name]

    def names(self) -> list[str]:
        return list(self.types)

    @classmethod
    def load(cls, directory: Path) -> Registry:
        """Load every ``*.yaml`` file in `directory`.

        Raises TypeRegistryError listing every problem in every file, not just the first.
        """
        problems: list[DefinitionProblem] = []
        types: dict[str, TypeDef] = {}
        files = sorted(directory.glob("*.yaml"))
        if not files:
            raise TypeRegistryError(
                [
                    DefinitionProblem(
                        str(directory),
                        "(folder)",
                        "no type files found",
                        "add at least one <type>.yaml file",
                    )
                ]
            )
        for path in files:
            typedef = _load_file(path, problems)
            if typedef is not None:
                types[typedef.name] = typedef
        _check_cross_references(types, problems)
        if problems:
            raise TypeRegistryError(problems)
        return cls(types)


def _load_file(path: Path, problems: list[DefinitionProblem]) -> TypeDef | None:
    try:
        raw = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    except YAMLError as exc:
        problems.append(
            DefinitionProblem(path.name, "(file)", f"not valid YAML: {exc}", "fix the YAML syntax")
        )
        return None
    if not isinstance(raw, dict):
        problems.append(
            DefinitionProblem(
                path.name,
                "(file)",
                "must be a mapping of keys",
                "start the file with 'type: <name>'",
            )
        )
        return None
    return _TypeFileReader(path, raw, problems).read()


_TOP_KEYS = {
    "type",
    "version",
    "layer",
    "description",
    "folder",
    "filename",
    "sensitivity_default",
    "singleton",
    "seat",
    "extra_fields",
    "fields",
    "states",
    "initial",
    "transitions",
    "sections",
    "strict_sections",
    "policy",
    "migrations",
}
_FIELD_KEYS = {
    "kind",
    "required",
    "list",
    "description",
    "values",
    "min",
    "max",
    "max_length",
    "pattern",
    "min_items",
    "max_items",
    "relation",
    "targets",
    "default",
}
_STEP_KEYS = {"from", "to", "rename", "drop", "set_default", "map_values"}


def did_you_mean(word: str, options: Sequence[str] | set[str]) -> str:
    close = difflib.get_close_matches(word, sorted(options), n=1)
    return f"did you mean '{close[0]}'?" if close else f"allowed: {', '.join(sorted(options))}"


class _TypeFileReader:
    def __init__(self, path: Path, raw: dict[str, Any], problems: list[DefinitionProblem]):
        self.path, self.raw, self.problems = path, raw, problems
        self.ok = True

    def problem(self, where: str, message: str, fix: str) -> None:
        self.ok = False
        self.problems.append(DefinitionProblem(self.path.name, where, message, fix))

    def unknown_keys(self, where: str, data: Mapping[str, Any], allowed: set[str]) -> None:
        for key in data:
            if key not in allowed:
                prefix = f"{where}." if where else ""
                self.problem(
                    f"{prefix}{key}", f"unknown key '{key}'", did_you_mean(str(key), allowed)
                )

    def enum(self, where: str, value: Any, enum: type[Enum], default: Enum | None = None) -> Any:
        if value is None and default is not None:
            return default
        options = [member.value for member in enum]
        if value not in options:
            self.problem(where, f"'{value}' is not allowed", f"use one of: {', '.join(options)}")
            return default if default is not None else next(iter(enum))
        return enum(value)

    def read(self) -> TypeDef | None:
        raw = self.raw
        self.unknown_keys("", raw, _TOP_KEYS)

        name = raw.get("type")
        if not isinstance(name, str) or not _TYPE_NAME.match(name):
            self.problem(
                "type",
                f"type name {name!r} is missing or invalid",
                "use lowercase letters, digits, '-' or '_', starting with a letter",
            )
            name = self.path.stem
        elif name != self.path.stem:
            self.problem(
                "type",
                f"type '{name}' is in file '{self.path.name}'",
                f"rename the file to '{name}.yaml' or the type to '{self.path.stem}'",
            )

        version = raw.get("version")
        if not isinstance(version, int) or isinstance(version, bool) or version < 1:
            self.problem(
                "version",
                f"version {version!r} must be a whole number of 1 or more",
                "set 'version: 1' for a new type",
            )
            version = 1

        layer = self.enum("layer", raw.get("layer"), Layer)
        description = raw.get("description")
        if not isinstance(description, str) or not description.strip():
            self.problem(
                "description",
                "description is missing",
                "add one sentence saying what this type is for",
            )
            description = ""

        folder = raw.get("folder")
        if not isinstance(folder, str) or not folder.strip() or folder.startswith(("/", ".")):
            self.problem(
                "folder",
                f"folder {folder!r} must be a relative folder path",
                "for example 'folder: \"09 Tasks\"'",
            )
            folder = ""
        filename = raw.get("filename", "{title}")
        self.check_template_string("filename", filename)
        self.check_template_string("folder", folder)

        sensitivity = self.enum(
            "sensitivity_default", raw.get("sensitivity_default"), Sensitivity, Sensitivity.PERSONAL
        )
        singleton = raw.get("singleton", False)
        if not isinstance(singleton, bool):
            self.problem("singleton", "singleton must be true or false", "write true or false")
            singleton = False
        seat = raw.get("seat", False)
        if not isinstance(seat, bool):
            self.problem("seat", "seat must be true or false", "write true or false")
            seat = False
        extra = self.enum("extra_fields", raw.get("extra_fields"), ExtraFields, ExtraFields.WARN)

        fields = self.read_fields(raw.get("fields", {}))
        states, initial, transitions = self.read_states(raw, fields)
        sections = self.read_sections(raw.get("sections", []))
        strict_sections = raw.get("strict_sections", False)
        if not isinstance(strict_sections, bool):
            self.problem("strict_sections", "must be true or false", "write true or false")
            strict_sections = False
        policy = self.read_policy(raw.get("policy", {}), layer)
        migrations = self.read_migrations(raw.get("migrations", []), version)

        if not self.ok:
            return None
        return TypeDef(
            name=name,
            confirmation_ops=frozenset(
                op
                for op, value in raw.get("policy", {}).items()
                if value in {"review", "owner_only"}
            ),
            version=version,
            layer=layer,
            description=description.strip(),
            folder=folder,
            filename=filename,
            sensitivity_default=sensitivity,
            singleton=singleton,
            extra_fields=extra,
            fields=fields,
            states=states,
            initial=initial,
            transitions=transitions,
            sections=sections,
            policy=policy,
            migrations=migrations,
            source_file=self.path.name,
            strict_sections=strict_sections,
            seat=seat,
        )

    def check_template_string(self, where: str, value: Any) -> None:
        if not isinstance(value, str) or not value.strip():
            if where == "filename":
                self.problem(where, "filename must be text", "for example 'filename: \"{title}\"'")
            return
        for placeholder in _PLACEHOLDER.findall(value):
            if placeholder not in FILENAME_PLACEHOLDERS:
                self.problem(
                    where,
                    f"unknown placeholder {{{placeholder}}}",
                    did_you_mean(placeholder, set(FILENAME_PLACEHOLDERS)),
                )
        if "/" in value and where == "filename":
            self.problem(where, "filename may not contain '/'", "put folders in 'folder'")

    # ------------------------------------------------------------------ fields

    def read_fields(self, raw: Any) -> dict[str, FieldSpec]:
        if not isinstance(raw, dict):
            self.problem(
                "fields",
                "fields must be a mapping of field names to specs",
                "write 'fields:' followed by indented 'name: {kind: text}' lines",
            )
            return {}
        specs: dict[str, FieldSpec] = {}
        for name, spec in raw.items():
            where = f"fields.{name}"
            if not isinstance(name, str) or not _FIELD_NAME.match(name):
                self.problem(
                    where,
                    f"field name {name!r} is invalid",
                    "use lowercase letters, digits and '_', starting with a letter",
                )
                continue
            if name in UNIVERSAL_FIELDS or name == "status":
                self.problem(
                    where,
                    f"'{name}' is a universal field and can't be redefined",
                    "remove it or choose another name",
                )
                continue
            if name in ("body", "sections"):
                self.problem(
                    where,
                    f"'{name}' is reserved for note text in JSON input",
                    "choose another name",
                )
                continue
            parsed = self.read_field(where, name, spec)
            if parsed is not None:
                specs[name] = parsed
        return specs

    def read_field(self, where: str, name: str, spec: Any) -> FieldSpec | None:
        if not isinstance(spec, dict):
            self.problem(where, "field spec must be a mapping", "for example '{kind: text}'")
            return None
        self.unknown_keys(where, spec, _FIELD_KEYS)
        kind_value = spec.get("kind")
        if kind_value not in [k.value for k in Kind]:
            self.problem(
                f"{where}.kind",
                f"kind {kind_value!r} is not allowed",
                f"use one of: {', '.join(k.value for k in Kind)}",
            )
            return None
        kind = Kind(kind_value)

        def flag(key: str) -> bool:
            value = spec.get(key, False)
            if not isinstance(value, bool):
                self.problem(
                    f"{where}.{key}", f"{key} must be true or false", "write true or false"
                )
                return False
            return value

        def number(key: str) -> float | None:
            value = spec.get(key)
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int | float)
            ):
                self.problem(
                    f"{where}.{key}", f"{key} must be a number", f"write a number for {key}"
                )
                return None
            return value

        def count(key: str) -> int | None:
            value = spec.get(key)
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value < 0
            ):
                self.problem(
                    f"{where}.{key}",
                    f"{key} must be a whole number of 0 or more",
                    f"write a whole number for {key}",
                )
                return None
            return value

        required, is_list = flag("required"), flag("list")
        minimum, maximum = number("min"), number("max")
        max_length, min_items, max_items = (
            count("max_length"),
            count("min_items"),
            count("max_items"),
        )
        description = spec.get("description", "")
        if not isinstance(description, str):
            self.problem(f"{where}.description", "description must be text", "write a sentence")
            description = ""

        values: tuple[str, ...] = ()
        if kind is Kind.ENUM:
            raw_values = spec.get("values")
            if (
                not isinstance(raw_values, list)
                or not raw_values
                or not all(isinstance(v, str) for v in raw_values)
            ):
                self.problem(
                    f"{where}.values",
                    "an enum needs a list of allowed text values",
                    "for example 'values: [low, normal, high]'",
                )
            elif len(set(raw_values)) != len(raw_values):
                self.problem(f"{where}.values", "values are listed twice", "remove the duplicates")
            else:
                values = tuple(raw_values)
        elif "values" in spec:
            self.problem(
                f"{where}.values",
                "only enum fields have values",
                "remove 'values' or set 'kind: enum'",
            )

        if (minimum is not None or maximum is not None) and kind not in (Kind.INTEGER, Kind.NUMBER):
            self.problem(
                where,
                "min and max only apply to integer and number fields",
                "remove them or change the kind",
            )
        if minimum is not None and maximum is not None and minimum > maximum:
            self.problem(where, f"min ({minimum}) is greater than max ({maximum})", "swap them")
        if (max_length is not None or "pattern" in spec) and kind is not Kind.TEXT:
            self.problem(
                where,
                "max_length and pattern only apply to text fields",
                "remove them or set 'kind: text'",
            )
        pattern = spec.get("pattern")
        if pattern is not None:
            try:
                re.compile(pattern)
            except (re.error, TypeError) as exc:
                self.problem(
                    f"{where}.pattern",
                    f"pattern is not a valid regular expression: {exc}",
                    "fix the regular expression",
                )
                pattern = None
        if (min_items is not None or max_items is not None) and not is_list:
            self.problem(where, "min_items and max_items need 'list: true'", "add 'list: true'")
        if min_items is not None and max_items is not None and min_items > max_items:
            self.problem(where, "min_items is greater than max_items", "swap them")

        relation, targets = None, ()
        if kind is Kind.RELATION:
            relation = spec.get("relation")
            if not isinstance(relation, str) or not _FIELD_NAME.match(relation):
                self.problem(
                    f"{where}.relation",
                    "a relation field needs a relation name",
                    "for example 'relation: part_of'",
                )
                relation = None
            raw_targets = spec.get("targets")
            if (
                not isinstance(raw_targets, list)
                or not raw_targets
                or not all(isinstance(t, str) for t in raw_targets)
            ):
                self.problem(
                    f"{where}.targets",
                    "a relation field needs a list of target types",
                    "for example 'targets: [project]', or '[\"*\"]' for any type",
                )
            else:
                targets = tuple(raw_targets)
        elif "relation" in spec or "targets" in spec:
            self.problem(
                where,
                "relation and targets only apply to relation fields",
                "remove them or set 'kind: relation'",
            )

        result = FieldSpec(
            name=name,
            kind=kind,
            required=required,
            list=is_list,
            description=description,
            values=values,
            minimum=minimum,
            maximum=maximum,
            max_length=max_length,
            pattern=pattern,
            min_items=min_items,
            max_items=max_items,
            relation=relation,
            targets=targets,
            default=spec.get("default"),
        )
        if result.default is not None:
            from brain.core.validate import check_value  # local import: validate uses this module

            for issue in check_value(result, result.default):
                self.problem(
                    f"{where}.default",
                    f"default {result.default!r}: {issue}",
                    "change the default so it matches the field",
                )
        return result

    # ------------------------------------------------------------------ states, sections, policy

    def read_states(
        self, raw: Mapping[str, Any], fields: Mapping[str, FieldSpec]
    ) -> tuple[tuple[str, ...], str | None, tuple[Transition, ...]]:
        states_raw = raw.get("states", [])
        if not isinstance(states_raw, list) or not all(isinstance(s, str) for s in states_raw):
            self.problem("states", "states must be a list of names", "for example '[todo, done]'")
            return (), None, ()
        if len(set(states_raw)) != len(states_raw):
            self.problem("states", "a state is listed twice", "remove the duplicate")
        states = tuple(states_raw)
        if not states:
            for key in ("initial", "transitions"):
                if key in raw:
                    self.problem(key, f"'{key}' needs 'states'", "add 'states' or remove it")
            return (), None, ()

        initial = raw.get("initial", states[0])
        if initial not in states:
            self.problem(
                "initial",
                f"initial state '{initial}' is not in states",
                f"use one of: {', '.join(states)}",
            )

        transitions: list[Transition] = []
        raw_transitions = raw.get("transitions", {})
        if not isinstance(raw_transitions, dict) or not raw_transitions:
            self.problem(
                "transitions",
                "a type with states needs transitions",
                "list allowed changes, for example 'todo->done: {}'",
            )
            return states, initial, ()
        for key, spec in raw_transitions.items():
            where = f"transitions.{key}"
            parts = str(key).split("->")
            if len(parts) != 2:
                self.problem(where, f"'{key}' is not written as 'from->to'", "write 'todo->done'")
                continue
            source, target = (part.strip() for part in parts)
            if source != "*" and source not in states:
                self.problem(
                    where, f"'{source}' is not a state", f"use one of: *, {', '.join(states)}"
                )
            if target not in states:
                self.problem(
                    where, f"'{target}' is not a state", f"use one of: {', '.join(states)}"
                )
            spec = spec or {}
            if not isinstance(spec, dict):
                self.problem(
                    where,
                    "a transition spec must be a mapping",
                    "write '{}' or '{requires: [...]}'",
                )
                continue
            self.unknown_keys(where, spec, {"requires"})
            requires = spec.get("requires", [])
            if not isinstance(requires, list) or not all(isinstance(r, str) for r in requires):
                self.problem(
                    f"{where}.requires",
                    "requires must be a list of field names",
                    "for example 'requires: [reason]'",
                )
                requires = []
            for name in requires:
                if name not in fields and name not in UNIVERSAL_FIELDS:
                    self.problem(
                        f"{where}.requires",
                        f"'{name}' is not a field of this type",
                        did_you_mean(name, set(fields)),
                    )
            transitions.append(Transition(source, target, tuple(requires)))
        return states, initial, tuple(transitions)

    def read_sections(self, raw: Any) -> tuple[str, ...]:
        if not isinstance(raw, list) or not all(isinstance(s, str) and s.strip() for s in raw):
            self.problem(
                "sections", "sections must be a list of headings", "for example '[Details, Notes]'"
            )
            return ()
        if len(set(raw)) != len(raw):
            self.problem("sections", "a section is listed twice", "remove the duplicate")
        return tuple(raw)

    def read_policy(self, raw: Any, layer: Layer) -> dict[str, PolicyAction]:
        policy = dict(DEFAULT_POLICY[layer])
        if not isinstance(raw, dict):
            self.problem(
                "policy",
                "policy must be a mapping of operations to actions",
                "for example 'policy: {delete: review}'",
            )
            return policy
        for op, action in raw.items():
            if op not in OPERATIONS:
                self.problem(
                    f"policy.{op}",
                    f"unknown operation '{op}'",
                    did_you_mean(str(op), set(OPERATIONS)),
                )
                continue
            policy[op] = self.enum(f"policy.{op}", action, PolicyAction, policy[op])
        return policy

    def read_migrations(self, raw: Any, version: int) -> tuple[MigrationStep, ...]:
        if not isinstance(raw, list):
            self.problem(
                "migrations", "migrations must be a list of steps", "see the format in the docs"
            )
            return ()
        steps: list[MigrationStep] = []
        for index, step in enumerate(raw):
            where = f"migrations[{index}]"
            if not isinstance(step, dict):
                self.problem(
                    where, "a migration step must be a mapping", "write '{from: 1, to: 2, ...}'"
                )
                continue
            self.unknown_keys(where, step, _STEP_KEYS)
            start, end = step.get("from"), step.get("to")
            if not isinstance(start, int) or not isinstance(end, int) or end != start + 1:
                self.problem(
                    where,
                    "each step must go from one version to the next",
                    "write 'from: N, to: N+1'",
                )
                continue
            rename = step.get("rename", {})
            drop = step.get("drop", [])
            set_default = step.get("set_default", {})
            map_values = step.get("map_values", {})
            if (
                not isinstance(rename, dict)
                or not isinstance(drop, list)
                or not isinstance(set_default, dict)
                or not isinstance(map_values, dict)
                or not all(isinstance(v, dict) for v in map_values.values())
            ):
                self.problem(
                    where,
                    "rename, set_default and map_values must be mappings; drop a list",
                    "check the step's layout",
                )
                continue
            steps.append(MigrationStep(start, end, rename, tuple(drop), set_default, map_values))
        expected = list(range(1, version))
        found = [step.from_version for step in steps]
        if self.ok and found != expected:
            self.problem(
                "migrations",
                f"version {version} needs steps from versions {expected or 'none'}, "
                f"found {found or 'none'}",
                "add one step per version increase, in order"
                if expected
                else "remove the migrations or raise the version",
            )
        return tuple(steps)


def _check_cross_references(
    types: Mapping[str, TypeDef], problems: list[DefinitionProblem]
) -> None:
    for typedef in types.values():
        for spec in typedef.fields.values():
            if spec.kind is not Kind.RELATION:
                continue
            for target in spec.targets:
                if target != "*" and target not in types:
                    problems.append(
                        DefinitionProblem(
                            typedef.source_file,
                            f"fields.{spec.name}.targets",
                            f"target type '{target}' does not exist",
                            did_you_mean(target, set(types)),
                        )
                    )
