"""Information-only transfer from another system. Never infer permission to copy."""

import re
from typing import Any

from brain.app.call import Call
from brain.kernel.envelope import Envelope, failure
from brain.kernel.types import UNIVERSAL_FIELDS, USE_LIMIT_KEYS, Kind, Registry
from brain.kernel.validation.citations import private_path
from brain.write import queue

GUIDANCE = (
    "Reuse identities, map facts to typed fields and link records. Reconstruct supported "
    "context in your own words under exact template headings, even where older import "
    "instructions prohibit sections. For new records use capture with sections (heading "
    "to plain text, up to 1800 characters each). For existing records read first and use "
    "update_section only on empty declared sections (create=true if absent). Preserve "
    "attribution, uncertainty and existing prose. Report gaps and verify saved bodies. "
    "Use append with date for reviewed supplements to populated sections. Preserve scalar "
    "values and list members. On a name collision resolve the identity first. Include "
    "evidence_refs as a list of up to 20 non-sensitive citations per record. "
    "Carry existing use_limits through as only_for or not_for lists. If protection cannot "
    "be preserved, defer that record. Do not put local file paths in citations. "
    "Skip confidential material and secrets. Use field names or unique relation names. "
    "Status changes require review. Keep all original list entries in order and add at the end. "
    "No original files, pasted text, raw body, Markdown headings, embeds or note/source dumps."
)
_REQUEST = re.compile(
    r"^migration(?:$|:| )|^(?:(?:please\s+)?(?:migrate|import|bring over|transfer|move)\b.{0,100}"
    r"\b(?:vaults?|exports?|old notes|previous system|digital profile|obsidian|notion|"
    r"evernote|roam|logseq|apple notes)\b)",
    re.I,
)
_ALLOWED = frozenset(
    {
        "session_start",
        "session_end",
        "route",
        "skills list",
        "types",
        "template",
        "me",
        "find",
        "read",
        "similar",
        "context",
        "resolve_people",
        "history",
        "capture",
        "update_field",
        "update_section",
        "append",
        "link",
        "check",
        "review list",
        "review show",
        "review confirm",
        "review decide",
        "review cancel",
        "permissions show",
        "lock",
    }
)
_EXCLUDED = {"source", "note", "document", "capture", "secret", "constitution", "role"}


def requested(text: str | None) -> bool:
    return bool(text and _REQUEST.search(text))


def _fact(value: Any, *, relation: bool = False) -> bool:
    if isinstance(value, list):
        return all(_fact(item, relation=relation) for item in value)
    if isinstance(value, str):
        if len(value) > 600 or any(c in value for c in "\n\r") or len(value.splitlines()) > 1:
            return False
        if relation and re.fullmatch(r"\[\[[^\[\]|#!]+\]\]", value):
            return not re.search(
                r"(?i)(?:^|[/\\])attachments[/\\]|\.(pdf|png|jpe?g|docx?|xlsx?|zip)\]\]$",
                value[2:],
            )
        return not (
            any(token in value for token in ("![", "[[", "]]", "\x00", "%%", "~~~"))
            or value.strip().startswith((">", "---", "===", "<"))
            or re.search(r"^\s*#{1,6}\s|\|.*\||\]\(|\x60{3}", value)
        )
    return isinstance(value, (int, float, bool)) or value is None


def _summary(value: Any) -> bool:
    """Bound reconstructed prose. Only the client sees the evidence for its claims."""
    return (
        isinstance(value, str)
        and 0 < len(value) <= 1800
        and bool(value.strip())
        and not any(token in value for token in ("\x00", "[[", "![", "```", "~~~", "%%"))
        and not any(
            line.strip().startswith(("#", ">", "---", "===", "<")) for line in value.splitlines()
        )
    )


def _references(refs: Any) -> bool:
    return (
        isinstance(refs, list)
        and len(refs) <= 20
        and all(
            isinstance(ref, str) and ref.strip() and not private_path(ref) and _fact(ref)
            for ref in refs
        )
    )


def _limits(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and bool(value)
        and value.keys() <= set(USE_LIMIT_KEYS)
        and all(isinstance(labels, list) and labels for labels in value.values())
        and all(
            isinstance(label, str) and re.search("[a-zA-Z0-9]", label) and _fact(label)
            for labels in value.values()
            for label in labels
        )
    )


def _record(item: Any, registry: Registry) -> bool:
    return (
        isinstance(item, dict)
        and isinstance(item.get("type"), str)
        and item["type"] not in _EXCLUDED
        and (kind := registry.types.get(item["type"])) is not None
        and item.get("sensitivity", kind.sensitivity_default.value) in ("personal", "public")
        and kind.sensitivity_default.value not in ("secret", "confidential")
        and _references(item.get("evidence_refs", []))
        and item.keys()
        <= set(kind.fields) | set(UNIVERSAL_FIELDS) | {"status", "sections", "evidence_refs"}
        and not item.keys() & {"body", "asset", "meta", "encrypted"}
        and ("use_limits" not in item or _limits(item["use_limits"]))
        and all(
            _fact(value, relation=key in kind.fields and kind.fields[key].kind is Kind.RELATION)
            for key, value in item.items()
            if key not in ("sections", "evidence_refs", "use_limits")
        )
        and isinstance(sections := item.get("sections", {}), dict)
        and sections.keys() <= set(kind.sections)
        and all(_summary(text) for text in sections.values())
    )


def editable(registry: Registry, kind: str | None, call: Call) -> bool:
    if not kind or kind in _EXCLUDED:
        return False
    definition = registry.types.get(kind)
    if call.name in ("update_section", "append"):
        return bool(definition and call.args["heading"] in definition.sections)
    field = call.args["name"]
    if call.name == "update_field" and field == "use_limits":
        return _limits(call.args["value"])
    if call.name == "update_field" and field == "evidence_refs":
        return _references(call.args["value"])
    if not definition or (
        field not in definition.fields and not (field == "status" and definition.stateful)
    ):
        return False
    if call.name == "link":
        return True
    spec = definition.fields.get(field)
    return _fact(call.args["value"], relation=bool(spec and spec.kind is Kind.RELATION))


def _field_input(name: str, value: Any) -> bool:
    if name == "use_limits":
        return _limits(value)
    if name == "evidence_refs":
        return _references(value)
    return (
        name not in {"asset", "body", "sections", "meta", "sensitivity", "type"}
        and value is not None
        and _fact(value, relation=True)
    )


def blocked(call: Call) -> Envelope | None:
    args, name, session = call.args, call.name, call.session
    if name == "session_start" and requested(args.get("topic")):
        args["mode"] = "migration"
    if name == "capture" and requested(args.get("origin")):
        session.mode = "migration"
    if session.mode != "migration":
        return None
    allowed = name in _ALLOWED
    if name == "session_start":
        allowed = args.get("mode") == "migration"
    elif name in {"review confirm", "review decide"}:
        proposal = queue.get(session.root, args["proposal_id"])
        allowed = bool(proposal and proposal.details.get("migration") == "information-only")
    elif name == "capture":
        registry = session.registry
        allowed = (
            not args.get("owner_text")
            and not args.get("excerpts")
            and _fact(args.get("origin"))
            and not private_path(args.get("origin") or "")
            and all(_record(record, registry) for record in args["records"])
        )
        if allowed:
            origin = args.get("origin") or "migration"
            args["origin"] = origin if origin.startswith("migration") else f"migration: {origin}"
    elif name in ("update_section", "append"):
        allowed = _summary(args["text"]) and (name != "append" or bool(args.get("date")))
    elif name == "update_field":
        allowed = _field_input(args["name"], args["value"])
    if allowed:
        return None
    return failure("information-only", "This session migrates information only.", GUIDANCE)
