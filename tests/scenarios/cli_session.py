"""CLI sessions as an AI client: session ids, private folders, proposals, parallel calls."""

import contextlib
import io
import json
import os
import shutil
import stat
import tempfile
from pathlib import Path

from brain.agency.safeguards import FEATURES
from brain.app.bus import dispatch
from brain.app.session import Session
from brain.onboarding.setup import actions, apply, local
from brain.onboarding.setup import env as envmod

t = Path(tempfile.mkdtemp(prefix="unibrain-reference-")).resolve()
src = t / "checkout"
(src / "docs/ai").mkdir(parents=True)
shutil.copy("docs/ai/START.md", src / "docs/ai/START.md")
fake = envmod.Env(
    platform="linux",
    home=t / "home",
    source=src,
    settings=t / "cfg/installation.json",
    system=t / "sys",
    which=lambda n: "/stub/obsidian" if n == "obsidian" else None,
    new_password=lambda r: "pw-for-checks-only",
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
from brain.agency import presets
from brain.history import changelog

changelog.apply_changes(
    root, op="test", by="owner", files=presets.changes(root, "careful"), consent=None
)
from brain.entrypoints.cli.main import main

results = []


def run(*argv, client="opencode", expect=True, env=None, label=None):
    out, err = io.StringIO(), io.StringIO()
    old = dict(os.environ)
    if env:
        os.environ.update(env)
    try:
        with (
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
            contextlib.suppress(SystemExit),
        ):
            main([*(["--client", client] if client else []), "--json", *argv])
    finally:
        os.environ.clear()
        os.environ.update(old)
    raw = out.getvalue() or err.getvalue()
    try:
        d = json.loads(out.getvalue())
    except ValueError:
        d = {"ok": False, "errors": [{"message": raw.strip()[:160]}]}
    ok = bool(d.get("ok"))
    msg = (d.get("errors") or [{}])[0].get("message", "") if not ok else ""
    good = ok == expect
    results.append(good)
    print(
        ("PASS" if good else "FAIL"), label or argv[-1] if len(argv) else "", "| ok=", ok, msg[:110]
    )
    return d


d = run("--session", "new", "session_start", label="start new session")
sid = d["data"]["session_id"]
place = local.config_path().parent / "sessions" / sid
print("   id:", sid, "| next:", d["data"]["session_next"][:60])
mode_dir = stat.S_IMODE(place.stat().st_mode)
mode_file = stat.S_IMODE((place / "state.json").stat().st_mode)
results.append(os.name == "nt" or (mode_dir == 0o700 and mode_file == 0o600))  # POSIX modes
print("   modes:", oct(mode_dir), oct(mode_file))
state = json.loads((place / "state.json").read_text())
print("   stored:", {k: state[k] for k in ("actor", "started", "mode")})
d = run(
    "--session",
    sid,
    "write",
    '{"type": "idea", "title": "Session idea", "statement": "Small tests first."}',
    label="write in session",
)
print("   warnings:", [w.get("code") for w in d.get("warnings", [])])
d = run(
    "write",
    '{"type": "idea", "title": "No session idea", "statement": "x"}',
    label="write without session",
)
print("   warnings without session:", [w.get("code") for w in d.get("warnings", [])])
run("find", "Session idea", env={"UNIBRAIN_SESSION": sid}, label="find via UNIBRAIN_SESSION")
d = run(
    "--session",
    sid,
    "write",
    '{"type": "goal", "title": "Run 5k", "statement": "Run 5k", "horizon": "3m", '
    '"measure": "under 30 min"}',
    label="goal (may need approval)",
)
pid = (d.get("data") or {}).get("proposal_id")
if pid:
    show = run("--session", sid, "review", "show", pid, label="review show")
    dg = show["data"]["review"]["approval"]["digest"]
    run(
        "--session",
        sid,
        "review",
        "decide",
        pid,
        dg,
        "approve",
        "yes, approve it",
        label="relay approval",
    )
    results.append(
        any("Run 5k" in p.read_text() for p in root.rglob("*.md") if "_brain" not in p.parts)
    )
    print("   goal written after approval:", results[-1])
else:
    results.append(False)
    print("   expected a proposal under Careful")
run("--session", sid, "find", "x", client="claude-code", expect=False, label="other client refused")
run("--session", "../../etc", "find", "x", expect=False, label="odd id refused")
run("--session", "new", "find", "x", expect=False, label="new only with session_start")
good = (place / "state.json").read_text()
(place / "state.json").write_text(
    good.replace('"started": true', '"started": true, "access": "all"')
)
run("--session", sid, "find", "x", expect=False, label="extra field refused")
(place / "state.json").write_text(good.replace('"actor": "ai:opencode"', '"actor": "owner"'))
run("--session", sid, "find", "x", expect=False, label="forged owner refused")
(place / "state.json").write_text(good)
# parallel calls in one session: separate processes, as real CLI calls are
import subprocess
import sys as _sys


def independent_call(*arguments):
    completed = subprocess.run(
        [_sys.executable, str(Path(__file__).with_name("_par_call.py")), str(t), *arguments],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    return json.loads(completed.stdout)


draft = independent_call(
    "write",
    json.dumps({"type": "note", "title": "Scoped approval", "body": "Headache after lunch."}),
)
pending = draft["data"]
token = pending["resume_session"]
assert token != pending["review"]["approval"]["session_id"]
confirm_args = [
    "review",
    "confirm",
    pending["proposal_id"],
    pending["review"]["approval"]["digest"],
    "yes",
]
assert not independent_call(*confirm_args)["ok"]
assert not independent_call("--session", sid, *confirm_args)["ok"]
assert independent_call("--session", token, *confirm_args)["ok"]
assert not independent_call("--session", token, *confirm_args)["ok"]
results.append(True)

archive = t / "unpublished.brain-backup"
plan = independent_call("manage_plan", "backup-create", "--destination", str(archive))
assert plan["ok"], plan
packet = plan["data"]
assert packet["preview"]["file"] == str(archive) and not archive.exists()
decision = [
    "manage_decide",
    packet["id"],
    "--digest",
    packet["digest"],
    "--decision",
    "reject",
    "--confirmation",
    "No, cancel this backup.",
]
rejected = independent_call(*decision)
assert rejected["ok"] and rejected["data"]["applied"] is False, rejected
assert not independent_call(*decision)["ok"]
assert not archive.exists()
results.append(True)

procs = [
    subprocess.Popen(
        [
            _sys.executable,
            str(Path(__file__).with_name("_par_call.py")),
            str(t),
            "--session",
            sid,
            "write",
            json.dumps({"type": "idea", "title": f"Parallel {i}", "statement": "x"}),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    for i in range(4)
]
codes = [(p.wait(), p.stdout.read()) for p in procs]
okays = [json.loads(out)["ok"] if out.strip() else False for _, out in codes]
results.append(all(okays))
print("   parallel processes ok:", okays)
json.loads((place / "state.json").read_text())
print("   state file still valid JSON")
run("--session", sid, "session_end", expect=False, label="end session (no git in test vault)")
results.append(not place.exists())
print("   folder removed:", not place.exists())
run("--session", sid, "find", "x", expect=False, label="ended id refused")
d = run("--session", sid, "session_start", label="start with ended id gives new id")
results.append(d["data"]["session_id"] != sid)
run(
    "setup_status",
    env={"UNIBRAIN_SESSION": "cs_bad"},
    client=None,
    label="unbound command ignores session",
)
print(f"{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results.values() if isinstance(results, dict) else results) else 1)
