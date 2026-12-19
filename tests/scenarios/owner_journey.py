"""One owner's whole cycle through the CLI as an AI client, on a fake machine (plan/19 part 5)."""

import contextlib
import io
import json
import shutil
import tempfile
from pathlib import Path

from brain.agency.safeguards import FEATURES
from brain.onboarding import management
from brain.onboarding.setup import env as envmod
from brain.onboarding.setup import local

t = Path(tempfile.mkdtemp(prefix="unibrain-reference-")).resolve()
src = t / "checkout"
(src / "docs/ai").mkdir(parents=True)
shutil.copy("docs/ai/START.md", src / "docs/ai/START.md")
log = []
answers = {"secret": [], "confirm": []}


def secret(kind, subject):
    log.append(("secret", kind))
    return answers["secret"].pop(0) if answers["secret"] else None


def confirm(op, lines):
    log.append(("confirm", op))
    return answers["confirm"].pop(0) if answers["confirm"] else False


MASTER = "master-for-checks"
fake = envmod.Env(
    platform="linux",
    home=t / "home",
    source=src,
    settings=t / "cfg/installation.json",
    system=t / "sys",
    which=lambda n: "/stub/obsidian" if n == "obsidian" else None,
    new_password=lambda r: MASTER,
    secret=secret,
    confirm=confirm,
)
(t / "home").mkdir()
(t / "cfg").mkdir()
local.config_path = lambda: fake.settings
envmod.Env.current = classmethod(lambda cls: fake)
from brain.entrypoints.cli.main import main

results = []


def check(label, ok, extra=""):
    results.append(bool(ok))
    print(("PASS" if ok else "FAIL"), label, str(extra)[:120])


def cli(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.suppress(SystemExit):
        main(["--client", "opencode", "--json", *argv])
    return json.loads(out.getvalue())


def decide(packet, words, command="manage_decide"):
    if command == "action":
        return cli(
            "--session",
            packet["resume_session"],
            "action",
            "decide",
            packet["id"],
            packet["digest"],
            "approve",
            words,
        )
    return cli(
        command,
        packet["id"],
        "--digest",
        packet["digest"],
        "--decision",
        "approve",
        "--confirmation",
        words,
    )


def plan(*args, click=None, secrets=None, words="yes, go ahead"):
    d = cli("manage_plan", *args)
    if not d["ok"]:
        return d
    if click is not None:
        answers["confirm"] = list(click)
    if secrets is not None:
        answers["secret"] = list(secrets)
    return decide(d["data"], words)


# 1. Setup from nothing, entirely through the AI's commands.
root = t / "home/Brain"
p = cli("setup_plan", "vault-setup", "--folder", str(root), "--name", "Pat")["data"]
check(
    "setup: vault created",
    decide(p, "yes, create it", "setup_decide")["ok"] and (root / "_brain/manifest.json").is_file(),
)
check(
    "setup: master password set privately", cli("setup_apply", "master-password")["data"].get("set")
)
p = cli("setup_plan", "client-connect")["data"]
check("setup: client connected", decide(p, "yes, connect it", "setup_decide")["ok"])
# 2. Onboarding as the owner would answer it in chat (quick track).
from brain.app.bus import dispatch
from brain.app.session import Session

o = Session(root, "owner")
for name, args in [
    ("onboarding_cv", {"decision": "declined"}),
    ("onboarding_track", {"track": "quick"}),
    (
        "onboarding_submit",
        {"content": {"type": "value", "title": "Honesty", "statement": "I tell the truth."}},
    ),
    (
        "onboarding_submit",
        {"content": {"type": "aspiration", "title": "Calm", "statement": "Become calm."}},
    ),
    (
        "onboarding_submit",
        {
            "content": {
                "type": "profile",
                "title": "Pat",
                "name": "Pat",
                "preferred_name": "Pat",
                "timezone": "Asia/Karachi",
            }
        },
    ),
    (
        "onboarding_submit",
        {
            "content": {
                "type": "constitution",
                "title": "Constitution",
                "red_lines": ["No health notes shared."],
            }
        },
    ),
    (
        "onboarding_submit",
        {
            "content": {
                "type": "note",
                "title": "AI boundaries",
                "tags": ["ai-boundaries"],
                "statement": "Filing may be delegated.",
            }
        },
    ),
    ("onboarding_privacy", {"profile": "standard"}),
    ("onboarding_decide", {"item": "file:_brain/privacy.yaml", "decision": "confirmed"}),
    ("dial set", {"mode": "balanced", "critic": "gentle", "disagree": "important"}),
    ("onboarding_decide", {"item": "file:_brain/dial.yaml", "decision": "confirmed"}),
    *[("self setup", {"feature": f, "disable": True}) for f in FEATURES],
    ("onboarding_decide", {"item": "self setup:choices", "decision": "confirmed"}),
    ("onboarding_finish", {}),
]:
    r = dispatch(o, name, args)
    assert r["ok"], (name, r["errors"])
check(
    "onboarding finished: ready",
    cli("setup_status")["data"]["complete"] and cli("--session", "new", "session_start")["ok"],
)
note = cli(
    "write", json.dumps({"type": "idea", "title": "Keep testing", "statement": "Small steps."})
)
idea = root / note["data"]["path"]
check("normal use: a note written", idea.is_file())
# 3. Back up, reset with the click (backup offered), restore into a new folder, switch to it.
out = t / "backups"
out.mkdir()
first = out / "first.brain-backup"
check(
    "backup created",
    plan("backup-create", "--destination", str(first), secrets=["bk"])["ok"] and first.is_file(),
)
d = cli("reset", "vault")
answers["confirm"] = [True]
answers["secret"] = ["bk2"]
r = decide(d["data"], "yes, reset the vault", "action")
check(
    "vault reset with click and automatic backup",
    r["ok"] and not idea.exists() and r["data"].get("backup"),
)
restored = t / "home/Brain-restored"
check(
    "backup restored into a new folder",
    plan(
        "backup-restore",
        "--archive",
        str(first),
        "--folder",
        str(restored),
        click=[True],
        secrets=["bk"],
    )["ok"]
    and (restored / note["data"]["path"]).is_file(),
)
check(
    "switched to the restored vault",
    plan("vault-move", "--folder", str(restored), click=[True], secrets=[MASTER])["ok"]
    and local.bound_vault() == restored,
)
root = restored
# 4. An interrupted reset, then recovery.
from brain.secrets import terminal

sel = management.plan("content")
orig = management.fileio.replace
n = 0


def boom(where, rel, text):
    global n
    if rel.endswith(".pending.json"):
        n += 1
        if n == 2:
            raise KeyboardInterrupt
    return orig(where, rel, text)


management.fileio.replace = boom
old_i = terminal.interactive
terminal.interactive = lambda: True
try:
    with contextlib.suppress(KeyboardInterrupt):
        management.execute(sel)
finally:
    management.fileio.replace = orig
    terminal.interactive = old_i
check("status names recovery", "recover" in cli("manage_status")["data"]["next_action"])
check(
    "recovered through chat",
    plan("recover")["ok"]
    and not management.journal_path().exists()
    and (root / note["data"]["path"]).is_file(),
)
# 5. Delete a backup (click), repair damaged settings, find a moved vault.
check(
    "backup deleted with click",
    plan("backup-delete", "--archive", str(first), click=[True])["ok"] and not first.exists(),
)
fake.settings.write_text("{broken")
check("damaged settings repaired", plan("repair-settings")["ok"] and local.bound_vault() is None)
moved = t / "home/Brain-moved"
root.rename(moved)
check(
    "moved vault reconnected",
    plan("vault-move", "--folder", str(moved), click=[True], secrets=[MASTER])["ok"]
    and local.bound_vault() == moved,
)
check("ready again after all of it", cli("setup_status")["data"]["complete"])
print("owner's private steps:", [k for k, _ in log])
print(f"{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results.values() if isinstance(results, dict) else results) else 1)
