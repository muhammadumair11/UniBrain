"""Reading the `fields` section of a type file."""

from __future__ import annotations

import re
from typing import Any

from brain.kernel.types.model import (
    _FIELD_NAME,
    UNIVERSAL_FIELDS,
    FieldSpec,
    Kind,
)
from brain.kernel.types.read_base import (
    _FIELD_KEYS,
    ReaderBase,
)
from brain.kernel.types.values import check_value


class FieldReader(ReaderBase):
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

        required = self._field_flag(where, spec, "required")
        is_list = self._field_flag(where, spec, "list")
        minimum = self._field_number(where, spec, "min")
        maximum = self._field_number(where, spec, "max")
        max_length, min_items, max_items = (
            self._field_count(where, spec, "max_length"),
            self._field_count(where, spec, "min_items"),
            self._field_count(where, spec, "max_items"),
        )
        description = spec.get("description", "")
        if not isinstance(description, str):
            self.problem(f"{where}.description", "description must be text", "write a sentence")
            description = ""

        values = self._field_values(where, kind, spec)
        self._check_number_range(where, kind, minimum, maximum)
        pattern = self._field_pattern(where, kind, spec, max_length)
        self._check_item_range(where, is_list, min_items, max_items)
        relation, targets = self._field_relation(where, kind, spec)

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
            for issue in check_value(result, result.default):
                self.problem(
                    f"{where}.default",
                    f"default {result.default!r}: {issue}",
                    "change the default so it matches the field",
                )
        return result

    def _field_flag(self, where: str, spec: dict[str, Any], key: str) -> bool:
        value = spec.get(key, False)
        if not isinstance(value, bool):
            self.problem(f"{where}.{key}", f"{key} must be true or false", "write true or false")
            return False
        return value

    def _field_number(self, where: str, spec: dict[str, Any], key: str) -> float | None:
        value = spec.get(key)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int | float)):
            self.problem(f"{where}.{key}", f"{key} must be a number", f"write a number for {key}")
            return None
        return value

    def _field_count(self, where: str, spec: dict[str, Any], key: str) -> int | None:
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

    def _field_values(self, where: str, kind: Kind, spec: dict[str, Any]) -> tuple[str, ...]:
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
                return tuple(raw_values)
        elif "values" in spec:
            self.problem(
                f"{where}.values",
                "only enum fields have values",
                "remove 'values' or set 'kind: enum'",
            )
        return ()

    def _check_number_range(
        self, where: str, kind: Kind, minimum: float | None, maximum: float | None
    ) -> None:
        if (minimum is not None or maximum is not None) and kind not in (Kind.INTEGER, Kind.NUMBER):
            self.problem(
                where,
                "min and max only apply to integer and number fields",
                "remove them or change the kind",
            )
        if minimum is not None and maximum is not None and minimum > maximum:
            self.problem(where, f"min ({minimum}) is greater than max ({maximum})", "swap them")

    def _field_pattern(
        self, where: str, kind: Kind, spec: dict[str, Any], max_length: int | None
    ) -> Any:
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
        return pattern

    def _check_item_range(
        self, where: str, is_list: bool, min_items: int | None, max_items: int | None
    ) -> None:
        if (min_items is not None or max_items is not None) and not is_list:
            self.problem(where, "min_items and max_items need 'list: true'", "add 'list: true'")
        if min_items is not None and max_items is not None and min_items > max_items:
            self.problem(where, "min_items is greater than max_items", "swap them")

    def _field_relation(
        self, where: str, kind: Kind, spec: dict[str, Any]
    ) -> tuple[Any, tuple[str, ...]]:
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
        return relation, targets

    # ------------------------------------------------------------------ states, sections, policy
