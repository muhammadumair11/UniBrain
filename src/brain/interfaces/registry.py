"""Resolve the type registry without relying on a source checkout."""

from dataclasses import replace
from functools import lru_cache
from importlib import resources
from pathlib import Path

from brain.core.types import Registry

_LOOP_FIELDS = {
    **{
        kind: ("supports_aspirations", "missed_aspirations") for kind in ("action", "event", "task")
    },
    "aspiration": ("target_count", "target_period_days"),
    "portrait": ("evidence_reason",),
}


@lru_cache(maxsize=1)
def _default_registry() -> Registry:
    with resources.as_file(resources.files("brain.interfaces").joinpath("default_types")) as path:
        return Registry.load(path)


@lru_cache(maxsize=16)
def _local_registry(directory: str, contents: tuple[tuple[str, bytes], ...]) -> Registry:
    """Cache parsing, keyed by exact definition contents rather than a session lifetime."""
    return Registry.load(Path(directory))


def load_registry(root: Path) -> Registry:
    local = root / "_brain" / "types"
    if not local.exists():
        return Registry(_default_registry().types.copy())
    contents = tuple((p.name, p.read_bytes()) for p in sorted(local.glob("*.yaml")))
    registry = _local_registry(str(local.resolve()), contents)
    types = registry.types.copy()
    types.setdefault("document", _default_registry()["document"])
    for kind, names in _LOOP_FIELDS.items():
        if kind not in types or (kind != "portrait" and "aspiration" not in types):
            continue
        definition = types[kind]
        missing = set(names) - definition.fields.keys()
        if missing:
            shipped = _default_registry()[kind]
            fields = {name: shipped.fields[name] for name in names if name in missing}
            types[kind] = replace(definition, fields={**definition.fields, **fields})
    return Registry(types)
