"""Vault moves, recovery, credentials and repairs through chat."""

import contextlib
import io
import json
import shutil
import tempfile
from pathlib import Path

from brain.agency.safeguards import FEATURES
from brain.app.bus import dispatch
from brain.app.session import Session
from brain.onboarding import choices, gate, management
from brain.onboarding.setup import actions, apply, local
from brain.onboarding.setup import env as envmod

t = Path(tempfile.mkdtemp(prefix="unibrain-reference-")).resolve()
src = t / "checkout"
(src / "docs/ai").mkdir(parents=True)
shutil.copy("docs/ai/START.md", src / "docs/ai/START.md")
calls = []
answers = {"secret": [], "confirm": []}


def secret(kind, subject):
    calls.append(("secret", kind, subject))
    return answers["secret"].pop(0) if answers["secret"] else None


def confirm(operation, lines):
    calls.append(("confirm", operation, tuple(lines)))
    return answers["confirm"].pop(0) if answers["confirm"] else False


MASTER = "pw-for-checks-only"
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
p = actions.prepare_vault(fake, t / "home/V", "Pat", actor="ai:opencode")
actions.decide(fake, p["id"], p["digest"], "approve", "yes", actor="ai:opencode")
apply.master_password(fake)
root = t / "home/V"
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
from brain.entrypoints.cli.main import main

results = []


def check(label, ok, extra=""):
    results.append(bool(ok))
    print(("PASS" if ok else "FAIL"), label, str(extra)[:150])


def cli(*argv, client="opencode"):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.suppress(SystemExit):
        main([*(["--client", client] if client else []), "--json", *argv])
    return json.loads(out.getvalue())


def go(*plan_args, words="yes, go ahead", confirm_with=None, secrets=None):
    d = cli("manage_plan", *plan_args)
    if not d["ok"]:
        return d
    if confirm_with is not None:
        answers["confirm"] = list(confirm_with)
    if secrets is not None:
        answers["secret"] = list(secrets)
    pk = d["data"]
    return cli(
        "manage_decide",
        pk["id"],
        "--digest",
        pk["digest"],
        "--decision",
        "approve",
        "--confirmation",
        words,
    )


# A backup restored into a second vault.
out = t / "out"
out.mkdir()
archive = out / "v.brain-backup"
assert go("backup-create", "--destination", str(archive), secrets=["b1"])["ok"]
second = t / "home/V2"
assert go(
    "backup-restore",
    "--archive",
    str(archive),
    "--folder",
    str(second),
    confirm_with=[True],
    secrets=["b1"],
)["ok"]
# Vault move.
d = cli("manage_plan", "vault-move", "--folder", str(second))
check(
    "move preview shows target rules",
    d["ok"]
    and set(d["data"]["preview"]["target_rules"]) >= {"autonomy", "grants", "onboarding_finished"},
    d["data"]["preview"].get("target_rules"),
)
check(
    "move to the same vault refused",
    not cli("manage_plan", "vault-move", "--folder", str(root))["ok"],
)
nopw = t / "home/NoPw"
shutil.copytree(second, nopw)
(nopw / "_brain/secret-store.json").unlink(missing_ok=True)
from brain.secrets import store as secret_store

(nopw / secret_store.CONFIG).unlink(missing_ok=True)
check(
    "move to a vault without a master password refused",
    not cli("manage_plan", "vault-move", "--folder", str(nopw))["ok"],
)
check(
    "move without click: still on V",
    go("vault-move", "--folder", str(second), confirm_with=[False])["data"]["status"] == "cancelled"
    and local.bound_vault() == root,
)
d = go("vault-move", "--folder", str(second), confirm_with=[True], secrets=["wrong"])
check(
    "move with wrong master password refused",
    not d["ok"] and local.bound_vault() == root,
    d["errors"][0]["message"] if not d["ok"] else "",
)
d = go("vault-move", "--folder", str(second), confirm_with=[True], secrets=[MASTER])
check("move with click and master password", d["ok"] and local.bound_vault() == second)
check(
    "window asked for the target's password",
    calls[-1] == ("secret", "vault-open", str(second)),
    calls[-1],
)
check(
    "move back",
    go("vault-move", "--folder", str(root), confirm_with=[True], secrets=[MASTER])["ok"]
    and local.bound_vault() == root,
)
# Missing vault: renamed on disk.
moved = t / "home/V-moved"
root.rename(moved)
st = cli("manage_status")["data"]
check(
    "status explains a missing vault",
    st["vault_present"] is False and "vault-move" in st["next_action"],
    st["next_action"],
)
g = gate.status(None, index=None)
check(
    "gate points to manage_status",
    g["stage"] == "vault-unavailable" and "manage_status" in g["next_action"],
    g.get("next_action"),
)
check(
    "move to the moved folder",
    go("vault-move", "--folder", str(moved), confirm_with=[True], secrets=[MASTER])["ok"]
    and local.bound_vault() == moved,
)
root = moved
# Recovery after an interrupted reset.
from brain.secrets import terminal

selected = management.plan("content")
orig = management.fileio.replace
count = 0


def interrupt(where, relative, text):
    global count
    if relative.endswith(".pending.json"):
        count += 1
        if count == 2:
            raise KeyboardInterrupt("simulated")
    return orig(where, relative, text)


management.fileio.replace = interrupt
saved_i = terminal.interactive
terminal.interactive = lambda: True
try:
    with contextlib.suppress(KeyboardInterrupt):
        management.execute(selected)
finally:
    management.fileio.replace = orig
    terminal.interactive = saved_i
st = cli("manage_status")["data"]
check(
    "status: recover first",
    st["pending_recovery"] and "recover" in st["next_action"],
    st["next_action"],
)
check(
    "gate recovery text points to chat",
    "manage_plan recover" in gate.status(None, index=None)["next_action"],
)
d = cli("manage_plan", "recover")
check(
    "recover preview lists files",
    d["ok"] and "restore" in d["data"]["preview"],
    {
        k: len(v) if isinstance(v, list) else v
        for k, v in d["data"]["preview"].items()
        if k != "notice"
    },
)
pk = d["data"]
d = cli(
    "manage_decide",
    pk["id"],
    "--digest",
    pk["digest"],
    "--decision",
    "approve",
    "--confirmation",
    "yes, recover it",
)
check(
    "recovered", d["ok"] and d["data"].get("recovered") and not management.journal_path().exists()
)
check("recover with nothing pending refused", not cli("manage_plan", "recover")["ok"])
# Credentials.
o = Session(root, "owner")
r = dispatch(
    o, "write", {"content": {"type": "secret", "title": "GitHub token", "service": "github"}}
)
print("   secret note:", r["ok"], (r.get("errors") or [{}])[0].get("message", ""))
d = go("credential-add", "--name", "GitHub token", secrets=["wrong-master"])
check(
    "credential with wrong master password refused",
    not d["ok"],
    d["errors"][0]["message"] if not d["ok"] else d["data"],
)
d = go("credential-add", "--name", "GitHub token", secrets=[MASTER, "ghp-123"])
check("credential stored", d["ok"] and d["data"].get("stored"), d.get("data"))
check(
    "window order: master then value",
    [c[1] for c in calls[-2:]] == ["master-unlock", "credential"],
    calls[-2:],
)
check("add again refused", not cli("manage_plan", "credential-add", "--name", "GitHub token")["ok"])
check(
    "rotate stored",
    go("credential-rotate", "--name", "GitHub token", secrets=[MASTER, "ghp-456"])["ok"],
)
check(
    "not a secret note refused", not cli("manage_plan", "credential-add", "--name", "Honesty")["ok"]
)
# Damaged onboarding decisions.
(root / choices.DECISIONS).write_text("[broken")
st = cli("manage_status")["data"]
check(
    "status: repair decisions", "repair-decisions" in (st["next_action"] or ""), st["next_action"]
)
check(
    "repair decisions",
    go("repair-decisions")["ok"] and json.loads((root / choices.DECISIONS).read_text()) == {},
)
check("repair when not damaged refused", not cli("manage_plan", "repair-decisions")["ok"])
# Damaged installation settings.
fake.settings.write_text("{broken")
st = cli("manage_status")["data"]
check("status: repair settings", "repair-settings" in st["next_action"], st["next_action"])
check(
    "gate repair text points to manage_status",
    "manage_status" in gate.status(None, index=None)["next_action"],
)
d = go("repair-settings")
check(
    "repair settings keeps a copy",
    d["ok"]
    and any(".unibrain-backup-" in p.name for p in fake.settings.parent.iterdir())
    and local.bound_vault() is None,
)
check(
    "reconnect after repair",
    go("vault-move", "--folder", str(root), confirm_with=[True], secrets=[MASTER])["ok"]
    and local.bound_vault() == root,
)
print(f"{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results.values() if isinstance(results, dict) else results) else 1)
