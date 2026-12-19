"""Commands for change history, undo and commits."""

import datetime as dt
import json
from typing import Any

from brain.agency import configuration, policy
from brain.app.command import command
from brain.app.session import Session
from brain.attention import alignment
from brain.features.common.responses import commit_response, read_response, write_response
from brain.history import changelog, gitbatch
from brain.kernel.envelope import Envelope, failure, message, response
from brain.kernel.io.lock import vault_lock
from brain.kernel.notes.catalog import (
    Catalog,
)
from brain.orchestration import views
from brain.read import reader
from brain.reason import learning, memory
from brain.write import create, edit, queue


@command("history", "Show change history for a vault note.", "history Garden --limit 10")
def history(
    session: Session, ref: str | None = None, *, limit: int = 20, purpose: str | None = None
) -> Envelope:
    path = ref
    if ref and not session.owner:
        target = reader.read_note(session.index, session.registry, ref, purpose=purpose)
        if not target.ok:
            return read_response(target)
        if target.withheld:
            return failure(
                "withheld", "History is restricted for this note.", "Ask the vault owner."
            )
        ref, path = target.id, target.path
    elif ref:
        catalog = Catalog.scan(session.root)
        located, problem = edit.locate(catalog, ref)
        if located:
            ref, path = catalog.id_for_path(located), located
        elif problem and problem.code == "ambiguous":
            return response(issues=[problem])
    if not ref and not path and not session.owner:
        return failure(
            "missing-ref", "A note reference is required.", "Supply the note ID or path."
        )
    changes = changelog.history(session.root, note_id=ref, path=path)
    limit = max(1, min(limit, 200))
    entries: list[Any] = list(reversed(changes[-limit:]))
    if not session.owner:
        entries = [
            {
                "id": item.id,
                "at": item.at,
                "by": item.by,
                "op": item.op,
                **({"migration": True} if item.details.get("migration") else {}),
            }
            for item in entries
        ]
    return response(
        {"changes": entries, "total": len(changes)},
        warnings=[
            message(
                "more-changes",
                "The history limit was reached.",
                "Increase limit to get more entries.",
            )
        ]
        if len(changes) > limit
        else [],
    )


@command("undo", "Undo locally or propose an exact reversal.", "undo c_01EXAMPLE")
def undo(session: Session, change_id: str) -> Envelope:
    original = changelog.find_change(session.root, change_id)
    if original and original.op == "client_setup":
        return failure(
            "client-configuration",
            "Client connection changes include external settings.",
            "Restore the client backup locally; note undo cannot reverse external files.",
        )
    if original and original.op in views.AUDIT_OPS:
        return failure(
            "export-audit",
            "This entry records an export action.",
            "Use view revoke or create a new export.",
        )
    if not session.owner:
        if original is None:
            raise KeyError(change_id)
        files = []
        for item in original.files:
            if item.path in configuration.PATHS.values():
                files.append(changelog.FileChange(item.path, item.after, item.before))
                continue
            if item.path.startswith(("_brain/", ".")) or not item.path.endswith(".md"):
                return failure(
                    "unsupported-undo",
                    "This receipt contains internal runtime data.",
                    "Use the matching maintenance command to prepare its reversal.",
                )
            from brain.kernel.access.purpose import denied
            from brain.kernel.notes.note import Note

            for text in (item.before, item.after):
                fields = Note.parse(text or "").fields()
                if (
                    fields.get("type") == "secret"
                    or fields.get("encrypted")
                    or fields.get("sensitivity") in {"confidential", "secret"}
                    or denied(fields.get("use_limits"), None)
                ):
                    return failure(
                        "unavailable-note",
                        "Undo includes restricted content.",
                        "Ask the owner to undo locally.",
                    )
            target = reader.read_note(session.index, session.registry, item.path)
            if not target.ok or target.withheld:
                return failure("unavailable-note", "Undo target is unavailable.", "Ask the owner.")
            files.append(changelog.FileChange(item.path, item.after, item.before))
        from brain.write.gateway import assess

        assess(
            session.index, op="undo", by=session.actor, files=files, details={"undoes": original.id}
        )
        proposed = queue.propose(
            session.root,
            op="undo",
            by=session.actor,
            files=files,
            note_id=original.note_id,
            details={"undoes": original.id},
            summary=f"Undo change {original.id}",
            context=session.current(),
        )
        return response({"proposal_id": proposed.id, "review": proposed.review, "applied": False})
    change = changelog.undo(
        session.root, change_id, by=session.actor, consent=session.current().consent
    )
    return response({"undoes": change.undoes, "paths": sorted(change.paths)}, change_id=change.id)


def _commit_needs_consent(session: Session, args: dict[str, Any]) -> bool:
    """Initializing history, or committing when AI commits are not allowed, needs a decision."""
    return bool(
        args.get("init")
        or policy.settings(session.root, "history").get("allow_ai_commit") is not True
    )


@command(
    "commit",
    "Commit local history when permitted; initialization is chat-confirmed.",
    'commit --reason "Garden updates"',
    consent=_commit_needs_consent,
)
def commit(session: Session, *, reason: str | None = None, init: bool = False) -> Envelope:
    if (
        not session.owner
        and not session.consented()
        and (init or policy.settings(session.root, "history").get("allow_ai_commit") is not True)
    ):
        return failure(
            "chat-confirmed",
            "AI history checkpoints need owner permission; initialization is chat-confirmed.",
            "Propose history.allow_ai_commit through configuration propose.",
        )
    return commit_response(
        gitbatch.commit(session.root, by=session.actor, reason=reason, init=init)
    )


@command("snapshot", "Capture a dated profile snapshot.", 'snapshot "Monthly review"')
def snapshot(session: Session, title: str = "Profile snapshot") -> Envelope:
    with vault_lock(session.root, by=session.actor):
        now = dt.datetime.now()
        records = memory.profile_records(session.index, session.registry, now.date())
        payload = json.dumps(records, ensure_ascii=False, indent=2)
        result = create.create_note(
            session.unit(),
            session.registry,
            {
                "type": "snapshot",
                "title": title,
                "kind": "profile",
                "period_end": now.date(),
                "sections": {"Snapshot": f"```json\n{payload}\n```"},
            },
            source=session.actor,
            now=now,
        )
    return write_response(result)


@command("authorship", "Report section authorship.", "authorship", confidential_read=True)
def authorship_report(
    session: Session,
    *,
    start: str | None = None,
    end: str | None = None,
    purpose: str | None = None,
) -> Envelope:
    first = dt.date.fromisoformat(start) if start else None
    last = dt.date.fromisoformat(end) if end else None
    if first and last and last < first:
        raise ValueError("Authorship end must be on or after start.")
    graph = alignment.Hierarchy(session.index, session.registry, purpose, session.access)
    return response(learning.authorship_report(session.root, graph, start=first, end=last))
