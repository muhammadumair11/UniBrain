"""Read and check one type file into a `TypeDef`."""

from __future__ import annotations

from brain.kernel.types.model import (
    _TYPE_NAME,
    ExtraFields,
    Layer,
    Sensitivity,
    TypeDef,
)
from brain.kernel.types.read_base import (
    _TOP_KEYS,
)
from brain.kernel.types.read_fields import (
    FieldReader,
)
from brain.kernel.types.read_rules import (
    RuleReader,
)


class TypeFileReader(FieldReader, RuleReader):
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
