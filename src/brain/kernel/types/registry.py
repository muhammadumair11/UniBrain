"""The type registry: load every type file in a folder, or refuse with the problems."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ruamel.yaml.error import YAMLError

from brain.kernel.blocks.yaml_text import read_yaml
from brain.kernel.types.model import (
    Kind,
    TypeDef,
)
from brain.kernel.types.problems import (
    DefinitionProblem,
    TypeRegistryError,
)
from brain.kernel.types.read_base import (
    did_you_mean,
)
from brain.kernel.types.reader import (
    TypeFileReader,
)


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
        raw = read_yaml(path)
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
    return TypeFileReader(path, raw, problems).read()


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
