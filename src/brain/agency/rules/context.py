"""What a write-policy rule sees: the call being judged and one file change within it."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from brain.agency import policy
from brain.history.changelog import FileChange
from brain.index.store import Index
from brain.kernel.notes.catalog import Catalog
from brain.kernel.notes.note import Note
from brain.kernel.policy import is_ai
from brain.kernel.types import Registry, TypeDef
from brain.kernel.types.resolve import load_registry


@dataclass
class Call:
    """One write call: who acts, which operation, under which role and constitution."""

    root: Path
    op: str
    by: str
    details: dict[str, Any]
    typedef: TypeDef | None
    registry: Registry | None
    catalog: Catalog
    role: str | None
    role_config: dict[str, Any]
    areas: set[str] = field(default_factory=set)
    review_reasons: set[str] = field(default_factory=set)
    clauses: dict[str, dict[str, str]] = field(default_factory=dict)

    @property
    def ai(self) -> bool:
        return is_ai(self.by)

    @property
    def operation(self) -> str:
        """Operations judged like another one: a rename changes a title and file name."""
        return policy.ALIASES.get(self.op, self.op)

    def types(self) -> Registry:
        if self.registry is None:
            self.registry = load_registry(self.root)
        return self.registry


@dataclass
class Change:
    """One file of the call, parsed once for every rule."""

    file: FileChange
    before: dict[str, Any]
    after: dict[str, Any]
    scope: set[str]
    current: TypeDef | None

    @property
    def fields(self) -> dict[str, Any]:
        return self.after or self.before


def open_call(
    index: Index,
    op: str,
    by: str,
    details: dict[str, Any],
    typedef: TypeDef | None,
    registry: Registry | None,
) -> Call:
    """Load the current types, catalog and role. An unknown role is refused here."""
    root = index.root
    if (root / "_brain/types").is_dir():
        registry = load_registry(root)
        if typedef is not None:
            typedef = registry.types.get(typedef.name)
    catalog = index.catalog(registry)
    role = details.get("role") if is_ai(by) else None
    role_config = policy.selected_role(root, catalog, role) if role else {}
    return Call(root, op, by, details, typedef, registry, catalog, role, role_config)


def read_change(call: Call, file: FileChange) -> Change:
    before = Note.parse(file.before or "").fields()
    after = Note.parse(file.after or "").fields()
    scope = policy.area_keys(call.root, call.catalog, before, file.path)
    scope.update(policy.area_keys(call.root, call.catalog, after, file.path))
    name = (after or before).get("type")
    current = None
    if call.typedef is not None and name == call.typedef.name:
        current = call.typedef
    elif isinstance(name, str) and call.ai:
        current = call.types().types.get(name)
    return Change(file, before, after, scope, current)
