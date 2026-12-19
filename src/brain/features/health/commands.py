"""Commands that check and repair vault health."""

from collections import Counter
from pathlib import Path

from brain.app.command import command
from brain.app.session import Session
from brain.history import asset_journal
from brain.index import store
from brain.kernel.envelope import Envelope, failure, message, response
from brain.onboarding.setup import health as doctor
from brain.read import check
from brain.write import fix
from brain.write.gateway import PolicyRefusal


def doctor_report(root: Path | None) -> Envelope:
    """Machine and vault health as an envelope; problems are errors."""
    findings = doctor.diagnose(root)
    checks = [
        {"name": item.name, "status": item.status, "detail": item.detail, "fix": item.fix}
        for item in findings
    ]
    counts = Counter(item.status for item in findings)
    return response(
        {
            "checks": checks,
            "counts": {status: counts[status] for status in ("ok", "warning", "problem")},
        },
        warnings=[
            message(f"doctor-{item.name}", item.detail, item.fix)
            for item in findings
            if item.status == "warning"
        ],
        errors=[
            message(f"doctor-{item.name}", item.detail, item.fix)
            for item in findings
            if item.status == "problem"
        ],
    )


@command(
    "doctor",
    "Check that UniBrain can run here and the vault is set up, without changing files.",
    "doctor",
    warns_unstarted=False,
)
def run_doctor(session: Session) -> Envelope:
    return doctor_report(session.root)


@command("check", "Check vault health without changing files.", "check")
def check_vault(session: Session) -> Envelope:
    report = check.check(session.root, session.registry, index_fresh=session.index.fresh)
    data = {
        "notes_checked": report.notes_checked,
        "versions": dict(report.versions),
        "recovery_required": asset_journal.pending(session.root),
        "pending_proposals": report.pending_proposals,
        "unobserved_edits": report.unobserved_edits,
        "counts": {"errors": len(report.errors), "warnings": len(report.warnings)},
    }
    if not session.owner:
        errors = (
            [
                message(
                    "vault-health",
                    "The vault has validation errors.",
                    "Ask the owner to run unibrain check for details.",
                )
            ]
            if report.errors
            else []
        )
        return response(data, errors=errors)
    warnings = [
        message(f.issue.code, f.issue.message, f.issue.fix, f.path) for f in report.warnings
    ]
    errors = [message(f.issue.code, f.issue.message, f.issue.fix, f.path) for f in report.errors]
    return response(data, warnings=warnings, errors=errors)


@command(
    "fix_ids",
    "Assign IDs to typed notes missing them (owner).",
    "check --fix ids",
    requires_confirmation=True,
)
def fix_ids(session: Session) -> Envelope:
    result = fix.fix_ids(
        session.root, session.registry, by=session.actor, consent=session.current().consent
    )
    return response({"fixed": result.fixed}, change_id=result.change.id if result.change else None)


@command("index rebuild", "Rebuild the derived search index.", "index rebuild")
def index_rebuild(session: Session) -> Envelope:
    report = store.refresh(session.root, session.registry, full=True)
    if session.owner:
        return response(report)
    return response(
        {
            "rebuilt": report.rebuilt,
            "added": len(report.added),
            "changed": len(report.changed),
            "removed": len(report.removed),
            "unchanged": report.unchanged,
        }
    )


@command(
    "migrate versions",
    "Preview compatible version updates or request chat review for a batch.",
    "migrate versions person",
)
def migrate_versions(
    session: Session, type_name: str, *, propose: bool = False, convert: bool = False
) -> Envelope:
    registry = session.registry
    if type_name not in registry:
        return failure("unknown-type", "Unknown record type.", "Choose a type from unibrain types.")
    typedef = registry[type_name]
    if asset_journal.pending(session.root):
        return failure(
            "recovery-required", "An interrupted change needs review.", "Run document recover."
        )
    plan = fix.version_batch(session.root, registry, type_name, convert=convert)
    batch = plan.files
    data = {
        "type": type_name,
        "target_version": typedef.version,
        "total": len(batch) + plan.remaining,
        "batch_size": len(batch),
        "remaining": plan.remaining,
        "paths": [item.path for item in batch],
        "blocked": plan.blocked,
        "issues": plan.issues,
        "changes": plan.changes,
        "convert": convert,
        "applied": False,
        "effect": (
            ("Review each listed field conversion. " if convert else "Only type_version changes. ")
            + "Encrypted, confidential, secret and "
            "purpose-limited notes are excluded."
        ),
    }
    if not propose or not batch:
        return response(data)
    try:
        submission = session.unit().submit(
            typedef,
            registry=registry,
            op="update_field",
            by=session.actor,
            files=batch,
            note_id=None,
            force_review=True,
            details={"field": "type_version", "migration": data, "review_cursor": [0, 0]},
            summary=f"Review {len(batch)} {type_name} records for migration to v{typedef.version}.",
        )
    except PolicyRefusal as exc:
        return failure("restricted", str(exc), "Check your permissions.")
    proposal = submission.proposal
    assert proposal is not None
    return response(
        {
            **data,
            "proposal_id": proposal.id,
            "status": proposal.status.value,
            "review_complete": True,
            "review": proposal.review,
        }
    )
