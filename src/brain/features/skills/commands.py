"""Commands that list, check, draft, install and route skills."""

from pathlib import Path
from typing import Any

from brain.agency import permissions
from brain.app import migration
from brain.app.command import command
from brain.app.session import Session
from brain.kernel.envelope import Envelope, failure, message, response
from brain.skills import draft as skill_draft
from brain.skills import gates, routing
from brain.skills import registry as skill_registry


def tools() -> set[str]:
    """The commands a skill may name, as the CLI spells them (private-input commands excluded)."""
    from brain.app import registry

    return {name for name, item in registry.engine_commands().items() if not item.private_input}


@command("skills list", "List the vault's skills and what each may do.", "skills list")
def skills_list(session: Session) -> Envelope:
    """The vault's skills, with what each may do."""
    router = routing.prepare_router(session.root)
    checks = [
        gates.apply(session.root, Path(item.folder), item, router=router)
        for item in skill_registry.check_all(session.root, session.registry, tools())
    ]
    return response({"skills": [item.as_dict() for item in checks]})


@command("route", "Recommend skills for a request.", 'route "Review my week"')
def route_request(session: Session, request: str) -> Envelope:
    """Recommend named skills or ask for clarification."""
    if not request.strip() or len(request) > 16_000:
        return failure("bad-request", "Give a short routing request.", "Send the request text.")
    result = routing.route(session.root, request.strip())
    if migration.requested(request.strip()) or any(step.skill == "import" for step in result.steps):
        session.mode = "migration"
    return response(
        {
            "steps": result.steps,
            **({"migration_rules": migration.GUIDANCE} if session.mode == "migration" else {}),
            "suggestion": result.suggestion,
            "question": result.question,
            "permission_routing": permissions.contract(),
        }
    )


@command("skills test", "Check a skill folder inside the vault.", "skills test _brain/skills/ask")
def skills_test(session: Session, folder: str) -> Envelope:
    """Check a skill or skill pack folder inside the vault before installing it."""
    target = (session.root / folder).resolve()
    if not target.is_relative_to(session.root.resolve()) or not target.is_dir():
        return failure("folder", "Give a folder inside the vault.", "Use a vault-relative path.")
    folders = (
        [target]
        if (target / "SKILL.md").is_file()
        else sorted(p for p in target.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())
    )
    checks = [
        gates.apply(session.root, p, skill_registry.check(p, session.registry, tools()))
        for p in folders
    ]
    problems = skill_registry.check_pack(target)
    return response(
        {"skills": [item.as_dict() for item in checks], "pack_problems": problems},
        errors=[
            message("skill-pack", problem, "Correct pack.yaml and test again.")
            for problem in problems
        ],
    )


@command("skills sync", "Make the vault's skills visible to AI clients (owner).", "skills sync")
def skills_sync(session: Session) -> Envelope:
    """Copy the vault's skills to where Claude Code, OpenCode and Codex find them (owner)."""
    return response(skill_registry.sync(session.root))


@command(
    "skills draft", "Generate an inactive workflow skill draft.", "skills draft @workflow.json"
)
def skills_draft(session: Session, spec: dict[str, Any]) -> Envelope:
    """Generate and check a draft skill for manual installation."""
    try:
        path, checked = skill_draft.draft(
            session.root, session.registry, tools(), spec, by=session.actor
        )
    except ValueError as exc:
        return failure("bad-skill-draft", str(exc), "Adjust the workflow and try again.")
    report = {"path": path, "enabled": False, "check": checked.as_dict()}
    if path is None:
        return response(
            report,
            errors=[
                message(
                    "skill-check",
                    "Draft did not pass validation.",
                    "Fix its listed problems and warnings.",
                )
            ],
        )
    return response(report)


@command(
    "skills install",
    "Install a skill or skill pack; an AI call returns a preview the owner decides in chat.",
    "skills install ~/packs/research --trust",
    requires_confirmation=True,
)
def skills_install(session: Session, folder: str, *, trust: bool = False) -> Envelope:
    """Install a skill or pack after checking it (owner); untrusted packs stay disabled."""
    target = Path(folder).expanduser()
    if not target.is_absolute() and (session.root / target).exists():
        target = session.root / target
    checks = skill_registry.install(session.root, target, session.registry, tools(), trust=trust)
    data = {"skills": [item.as_dict() for item in checks], "enabled": trust}
    if not checks or any(not item.ok for item in checks):
        return response(
            data,
            errors=[message("skill-check", "Nothing was installed.", "Fix the listed problems.")],
        )
    return response(data)
