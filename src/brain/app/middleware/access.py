"""Confidential grants for reads, and visibility checks for AI edits.

The visibility check and the edit share one vault lock, so a note cannot become hidden
between the check and the write.
"""

from dataclasses import replace

from brain.app import migration
from brain.app.call import Call, Next
from brain.kernel.access.visibility import Access
from brain.kernel.envelope import Envelope, failure
from brain.kernel.io.lock import vault_lock
from brain.kernel.types import Kind
from brain.read.reader import read_note


def middleware(call: Call, next: Next) -> Envelope:
    command, session, args = call.command, call.session, call.args
    assert command is not None
    if command.confidential_read:
        purpose = args.get("purpose")
        grant = session.confidential.active(purpose)
        if grant is not None:
            active = replace(session, access=Access(confidential=True, note_key=grant[1]))
            active.context = session.context  # the copy keeps this call's request context
            active._index = session._index
            active.dispatcher = session.dispatcher
            active.calls = session.calls
            result = next(replace(call, session=active))
            if session.confidential.active(purpose) != grant:
                return failure(
                    "confidential-locked",
                    "Confidential access ended during the read.",
                    "Request access again or repeat the read while locked.",
                )
            return result
    if (session.owner and session.mode != "migration") or not command.edits_ref:
        return next(call)
    with vault_lock(session.root, by=session.actor):
        return _checked_edit(call, next)


def _checked_edit(call: Call, next: Next) -> Envelope:
    command, session, args = call.command, call.session, call.args
    assert command is not None
    target = read_note(session.index, session.registry, args["ref"], purpose=args.get("purpose"))
    if not target.ok or target.withheld:
        return failure(
            "unavailable-note",
            "The note is unavailable for editing in this session.",
            "Check the note reference or ask the vault owner.",
        )
    if call.name == "link" and target.type and target.type in session.registry.types:
        definition = session.registry.types[str(target.type)]
        args["name"] = definition.relation_field(args["name"])
        fields = [k for k, v in definition.fields.items() if v.kind is Kind.RELATION]
        if args["name"] not in fields:
            return failure(
                "not-a-relation",
                "Choose a unique relation field.",
                "Use one of: " + (", ".join(fields) or "none"),
            )
    if session.mode == "migration" and not migration.editable(session.registry, target.type, call):
        return failure("information-only", "Use a declared field or section.", migration.GUIDANCE)
    if command.link_target is not None:
        linked = read_note(session.index, session.registry, args[command.link_target])
        if not linked.ok or (
            linked.withheld and (session.mode == "migration" or args["name"] == "contradicts")
        ):
            return failure(
                "unavailable-note",
                "The linked note could not be resolved.",
                "Use the note ID or title from find.",
            )
    return next(call)
