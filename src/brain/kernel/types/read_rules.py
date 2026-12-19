"""Reading states, sections, policy and migrations from a type file."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from brain.kernel.types.model import (
    DEFAULT_POLICY,
    OPERATIONS,
    UNIVERSAL_FIELDS,
    FieldSpec,
    Layer,
    MigrationStep,
    PolicyAction,
    Transition,
)
from brain.kernel.types.read_base import (
    _STEP_KEYS,
    ReaderBase,
    did_you_mean,
)


class RuleReader(ReaderBase):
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
            transition = self._read_transition(key, spec, states, fields)
            if transition is not None:
                transitions.append(transition)
        return states, initial, tuple(transitions)

    def _read_transition(
        self, key: Any, spec: Any, states: tuple[str, ...], fields: Mapping[str, FieldSpec]
    ) -> Transition | None:
        where = f"transitions.{key}"
        parts = str(key).split("->")
        if len(parts) != 2:
            self.problem(where, f"'{key}' is not written as 'from->to'", "write 'todo->done'")
            return None
        source, target = (part.strip() for part in parts)
        if source != "*" and source not in states:
            self.problem(where, f"'{source}' is not a state", f"use one of: *, {', '.join(states)}")
        if target not in states:
            self.problem(where, f"'{target}' is not a state", f"use one of: {', '.join(states)}")
        spec = spec or {}
        if not isinstance(spec, dict):
            self.problem(
                where,
                "a transition spec must be a mapping",
                "write '{}' or '{requires: [...]}'",
            )
            return None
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
        return Transition(source, target, tuple(requires))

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
            if type(start) is not int or type(end) is not int or end != start + 1:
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
            keys = [*rename, *rename.values(), *drop, *set_default, *map_values]
            if not all(isinstance(key, str) and key.strip() for key in keys):
                self.problem(
                    where, "migration field names must be nonempty text", "check field names"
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
