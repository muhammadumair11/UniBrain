"""Owner-facing permission forms and task views for the local approval center."""

import datetime as dt
import html
from pathlib import Path
from typing import Any
from uuid import uuid4

from brain.agency import configuration, grants, operations, permissions
from brain.core import fileio
from brain.history import changelog
from brain.interfaces.registry import load_registry
from brain.onboarding import gate, recipe
from brain.write import queue


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def form_start(endpoint: str, csrf: str, **hidden: str) -> str:
    return (
        f"<form method='post' action='{esc(endpoint)}'>"
        f"<input type='hidden' name='csrf' value='{esc(csrf)}'>"
        + "".join(
            f"<input type='hidden' name='{esc(k)}' value='{esc(v)}'>" for k, v in hidden.items()
        )
    )


def field(
    name: str, label: str, value: Any = "", *, multiline: bool = False, required: bool = False
) -> str:
    needed = " required" if required else ""
    control = (
        f"<textarea name='{esc(name)}' rows='3'{needed}>{esc(value)}</textarea>"
        if multiline
        else f"<input name='{esc(name)}' value='{esc(value)}'{needed}>"
    )
    return f"<label class='field'>{esc(label)} {control}</label>"


def revision(root: Path) -> str:
    return operations.fingerprint(fileio.read_text(root, permissions.PATH))


def permission_forms(root: Path, csrf: str) -> str:
    values = permissions.load(root)
    current = revision(root)
    result = (
        "<section id='permissions'><h2>Permission settings</h2>"
        "<p>New or expanded authority is previewed as a proposal before you approve it. "
        "Chat assent is client-attested. Protected changes always keep local review.</p>"
    )
    result += form_start("/permissions", csrf, action="settings", revision=current)
    result += field(
        "chat_types",
        "Record types eligible for chat approval (one per line)",
        "\n".join(values["chat_types"]),
        multiline=True,
    )
    result += field(
        "expires_minutes", "Chat proposal lifetime in minutes", values["expires_minutes"]
    )
    result += "<button>Preview approval settings</button></form></section>"
    for grant in values.get("grants", []):
        used = grants.usage(root, grant["id"])
        result += (
            f"<section><h3>{esc(grant['id'])}</h3><p>Client: {esc(grant['actor'])}. "
            f"Scope: {esc(grant['kind'])}. {'Paused' if grant.get('paused') else 'Active'}. "
            f"Uses {used['uses']}/{grant['max_uses']}; files {used['files']}/{grant['max_files']}. "
            f"Expires {esc(grant['expires_at'])}.</p>"
            f"<p>Actions: {esc(', '.join(grant['operations']))}. "
            f"Records: {esc(', '.join(grant['types']))}. "
            f"Paths: {esc(', '.join(grant['paths']))}.</p>"
        )
        result += form_start("/permissions", csrf, revision=current, grant_id=grant["id"])
        result += (
            "<button name='action' value='revoke'>Revoke</button>"
            + (
                "<button name='action' value='resume'>Preview resuming permission</button>"
                if grant.get("paused")
                else "<button name='action' value='pause'>Pause immediately</button>"
            )
            + "</form>"
        )
        result += "<details><summary>Edit this permission</summary>" + grant_form(root, csrf, grant)
        result += "</details></section>"
    result += (
        "<section><h2>Create a scoped permission</h2>" + grant_form(root, csrf, {}) + "</section>"
    )
    return result


def choose(name: str, label: str, options: list[tuple[str, str]], selected: str = "") -> str:
    result = f"<label class='field'>{esc(label)} <select name='{esc(name)}'>"
    result += "<option value=''>Choose if applicable</option>"
    for value, title in options:
        active = " selected" if value == selected else ""
        result += f"<option value='{esc(value)}'{active}>{esc(title)}</option>"
    if selected and selected not in {v for v, _ in options}:
        result += f"<option value='{esc(selected)}' selected>Previously selected context</option>"
    return result + "</select></label>"


def grant_form(root: Path, csrf: str, grant: dict[str, Any]) -> str:
    result = form_start(
        "/permissions", csrf, action="save", revision=revision(root), grant_id=grant.get("id", "")
    )
    proposals = queue.list_proposals(root, None)
    tasks = operations.list_operations(root, queue.OWNER)
    history = list(changelog.read_log(root))
    actors = {p.by for p in proposals} | {c.by for c in history} | {grant.get("actor", "")}
    actors = {a for a in actors if a.startswith("ai:")}
    result += choose(
        "actor",
        "Which AI client may use this permission?",
        [(a, a.removeprefix("ai:")) for a in sorted(actors)],
        grant.get("actor", ""),
    )
    result += (
        "<label class='field'>Scope <select name='kind' required>"
        "<option value=''>Choose scope</option>"
    )
    for kind, label in (
        ("task", "One bounded task"),
        ("session", "This client session"),
        ("standing", "Standing rule until expiry"),
    ):
        chosen = " selected" if grant.get("kind") == kind else ""
        result += f"<option value='{kind}'{chosen}>{label}</option>"
    result += "</select></label>"
    result += "<fieldset><legend>Allowed actions</legend>"
    for value, label in (
        ("create", "Create records"),
        ("capture", "Save a batch"),
        ("append", "Add entries"),
        ("update_field", "Edit record properties"),
        ("update_section", "Edit a section"),
        ("link", "Connect records"),
    ):
        checked = " checked" if value in grant.get("operations", []) else ""
        result += (
            f"<label><input type='checkbox' name='operations' value='{value}'{checked}>"
            f"{label}</label><br>"
        )
    result += "</fieldset>"
    result += field(
        "types",
        "Allowed record types (one per line; for example note, source, task)",
        "\n".join(grant.get("types", [])),
        multiline=True,
        required=True,
    )
    result += field(
        "paths",
        "Allowed folders or records (one per line; end a folder with /)",
        "\n".join(grant.get("paths", [])),
        multiline=True,
        required=True,
    )
    result += choose(
        "operation_id",
        "Planned task (for a bounded task permission)",
        [(t["id"], t["title"]) for t in tasks if t["status"] == "active"],
        grant.get("operation_id", ""),
    )
    sessions = {
        t["session_id"]: t["actor"].removeprefix("ai:") + " — " + t["title"]
        for t in tasks
        if t.get("session_id")
    }
    sessions.update(
        {
            p.details["approval_route"]["session_id"]: p.by.removeprefix("ai:")
            + " — review session"
            for p in proposals
            if p.details.get("approval_route", {}).get("session_id")
        }
    )
    result += choose(
        "session_id",
        "Connected session (for a session permission)",
        list(sessions.items()),
        grant.get("session_id", ""),
    )
    result += choose(
        "duration_minutes",
        "How long may this permission last?",
        [("15", "15 minutes"), ("60", "1 hour"), ("1440", "1 day"), ("10080", "1 week")],
    )
    result += "<details><summary>Additional scope limits and exact expiry</summary>"
    for name, label in (
        ("fields", "Allowed fields (optional; update_field permissions only)"),
        ("areas", "Allowed areas (optional)"),
        ("projects", "Allowed project paths (optional)"),
        ("purposes", "Allowed purposes (optional)"),
    ):
        result += field(
            name,
            label + " — one per line",
            "\n".join(grant.get(name, [])),
            multiline=True,
            required=False,
        )
    for name, label, fallback in (
        ("expires_at", "Exact expiry (optional if a duration was selected; include timezone)", ""),
        ("task_id", "Custom task context (advanced; normally selected from the task list)", ""),
    ):
        result += field(name, label, grant.get(name, fallback))
    result += "</details>"
    for name, label, count_default in (
        ("max_uses", "Maximum write operations", 1),
        ("max_files", "Maximum changed files", 1),
    ):
        result += field(
            name,
            label,
            grant.get(name, count_default),
            required=True,
        )
    personal = " selected" if grant.get("sensitivity", "personal") == "personal" else ""
    public = " selected" if grant.get("sensitivity") == "public" else ""
    result += (
        "<label class='field'>Maximum sensitivity <select name='sensitivity'>"
        f"<option value='personal'{personal}>Personal</option>"
        f"<option value='public'{public}>Public only</option></select></label>"
    )
    sample = grant.get("sample", {})
    approved = [
        c
        for c in history
        if c.details.get("approval_channel") in {"local-owner", "chat-client-attested"}
    ][-40:]
    result += choose(
        "sample_change",
        "Reviewed sample to repeat (optional)",
        [(c.id, ", ".join(sorted(c.paths))) for c in approved],
        sample.get("change_id", ""),
    )
    result += field(
        "sample_method",
        "Method to repeat (leave blank to use the selected task's method)",
        sample.get("method", ""),
        multiline=True,
    )
    result += (
        "<p>Destination: this vault only. This permission cannot authorize "
        "sending or external sharing.</p>"
    )
    return result + "<button>Preview scoped permission</button></form>"


def permission_action(root: Path, values: dict[str, str]) -> str:
    if values.get("revision") != revision(root):
        raise ValueError("Permission settings changed. Refresh and review current authority.")
    current = permissions.load(root)
    action = values.get("action")
    identifier = values.get("grant_id", "")
    existing = next((g for g in current.get("grants", []) if g["id"] == identifier), None)
    if action == "settings":
        patch: dict[str, Any] = {
            "chat_types": lines(values.get("chat_types", "")),
            "expires_minutes": int(values.get("expires_minutes", "30")),
        }
    elif action in {"pause", "resume", "revoke"}:
        if existing is None:
            raise ValueError("Permission no longer exists.")
        updated = []
        for grant in current.get("grants", []):
            if grant["id"] != identifier:
                updated.append(grant)
            elif action != "revoke":
                updated.append({**grant, "paused": action == "pause"})
        patch = {"grants": updated}
    elif action == "save":
        expires_at = values.get("expires_at", "")
        if values.get("duration_minutes"):
            duration = int(values["duration_minutes"])
            if duration not in {15, 60, 1440, 10080}:
                raise ValueError("Choose an available permission duration.")
            expires_at = (dt.datetime.now(dt.UTC) + dt.timedelta(minutes=duration)).isoformat()
        grant = {
            "id": identifier or "g_" + uuid4().hex[:16],
            "actor": values.get("actor", ""),
            "kind": values.get("kind", ""),
            "expires_at": expires_at,
            "max_uses": int(values.get("max_uses", "1")),
            "max_files": int(values.get("max_files", "1")),
            "sensitivity": values.get("sensitivity", "personal"),
            "destinations": ["vault"],
        }
        for name in ("types", "operations", "paths", "fields", "areas", "projects", "purposes"):
            items = lines(values.get(name, ""))
            if items:
                grant[name] = items
        for name in ("session_id", "task_id", "operation_id"):
            if values.get(name):
                grant[name] = values[name]
        if grant["kind"] == "task" and grant.get("operation_id") and not grant.get("task_id"):
            grant["task_id"] = grant["operation_id"]
        if values.get("sample_change"):
            method = values.get("sample_method", "").strip()
            if not method and grant.get("operation_id"):
                method = operations.load(root, grant["operation_id"], grant["actor"])["method"]
            if not method:
                raise ValueError("Describe the sample method before granting its reuse.")
            grant["sample"] = {
                "change_id": values["sample_change"],
                "method": method,
                "method_digest": operations.fingerprint(method),
            }
        patch = {
            "grants": [g for g in current.get("grants", []) if g["id"] != identifier] + [grant]
        }
    else:
        raise ValueError("Choose a supported permission action.")
    files = configuration.changes(root, {"permissions": patch})
    proposal = queue.propose(
        root,
        op="configuration",
        by=queue.OWNER,
        files=files,
        note_id=None,
        details={},
        summary="Owner permission change: " + str(action),
    )
    if action in {"pause", "revoke"}:
        queue.approve(root, proposal.id, by=queue.OWNER)
        return "Permission reduced. Future writes recheck authority before committing."
    return "Review the new permission proposal above before approving future authority."


def lines(value: str) -> list[str]:
    return list(dict.fromkeys(p.strip() for p in value.splitlines() if p.strip()))


def onboarding_forms(root: Path, csrf: str) -> str:
    state = gate.status(root)
    if state.get("ready"):
        return ""
    if state.get("stage") == "open-vault":
        return (
            "<section><h2>Open your vault in Obsidian</h2>"
            "<p>Open the configured vault folder before confirming.</p>"
            + form_start("/onboarding", csrf, item="opened", decision="confirmed")
            + "<button>I have opened this vault in Obsidian</button></form></section>"
        )
    progress = recipe.progress(root, load_registry(root))
    result = "<section><h2>Onboarding decisions</h2><p>Required answers cannot be skipped.</p>"
    for item in progress["pending"]:
        if item["required"] or item["template"] == "cv":
            continue
        result += f"<p>{esc(item['what'])}</p>"
        result += form_start("/onboarding", csrf, item=item["id"])
        result += (
            "<button name='decision' value='declined'>Decline this optional item</button>"
            "<button name='decision' value='not-applicable'>Not applicable</button></form>"
        )
    return result + "</section>"


def task_views(root: Path, csrf: str) -> str:
    from brain.interfaces.commands import Session

    owner = Session(root, queue.OWNER)
    tasks = operations.list_operations(root, queue.OWNER)
    if not tasks:
        return ""
    result = "<section><h2>Tasks and grouped changes</h2>"
    for task in reversed(tasks[-30:]):
        task = operations.status(owner, task["id"])
        result += (
            f"<details><summary>{esc(task['title'])} — {esc(task['status'])}</summary>"
            f"<p>Method: {esc(task['method'])}</p><ul>"
        )
        for action in task["actions"]:
            result += (
                f"<li>{esc(action['id'])}: {esc(action['command'])}, {esc(action['status'])}. "
                f"Depends on: {esc(', '.join(action['depends_on']) or 'none')}.</li>"
            )
        result += "</ul>"
        result += form_start("/task", csrf, operation_id=task["id"])
        result += (
            "<button name='action' value='cancel'>Stop task</button>"
            "<button name='action' value='undo'>Preview grouped undo</button></form>"
            f"<p><a href='/report?id={esc(task['id'])}'>Download task report</a></p></details>"
        )
    return result + "</section>"
