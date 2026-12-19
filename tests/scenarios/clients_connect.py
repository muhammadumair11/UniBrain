"""Connecting AI clients: guides, skills, permission files and hooks, and removing them."""

import contextlib
import io
import json
import os
import re
import shlex
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path

from brain.agency.safeguards import FEATURES
from brain.app.bus import dispatch
from brain.app.session import Session
from brain.onboarding.setup import actions, apply, connect, local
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
results = []


def check(label, ok, extra=""):
    results.append(bool(ok))
    print(("PASS" if ok else "FAIL"), label, str(extra)[:200])


from brain.entrypoints.cli.main import main


def cli(argv, stdin=None, env=None):
    out = io.StringIO()
    old_env = dict(os.environ)
    old_in = sys.stdin
    if env:
        os.environ.update(env)
    if stdin is not None:
        sys.stdin = io.StringIO(stdin)
    try:
        with contextlib.redirect_stdout(out):
            try:
                code = main(argv)
            except SystemExit as e:
                code = e.code
    finally:
        os.environ.clear()
        os.environ.update(old_env)
        sys.stdin = old_in
    return code, out.getvalue()


# Hook before onboarding is finished: a note, exit 0, nothing left behind.
code, out = cli(
    ["--client", "claude-code", "client_hook", "session-start"],
    stdin='{"session_id": "conv-1"}',
    env={"CLAUDE_ENV_FILE": str(t / "envfile")},
)
sess = local.config_path().parent / "sessions"
check("hook before ready: exit 0 and a note", code == 0 and "not ready" in out, out.strip())
check(
    "hook before ready: no session left",
    not any(p.name.startswith("cs_") for p in sess.iterdir()) if sess.is_dir() else True,
)
# Connect: preview and apply.
(src / ".claude/commands").mkdir(parents=True)
(src / ".claude/commands/unibrain-status.md").write_text("mine\n")
(root / ".claude").mkdir(exist_ok=True)
(root / ".claude/settings.json").write_text(
    json.dumps({"permissions": {"allow": ["Write(notes/**)"]}})
)
plan = connect.plan(fake, permissions=True)
pv = plan.preview()
states = pv["client_commands"]
check(
    "preview: 9 command files",
    len(states) == 9
    and states[".claude/commands/unibrain-status.md"] == "kept"
    and list(states.values()).count("add") == 8,
    states,
)
claude_patch = json.loads(pv["ask_before_send"][".claude/settings.json"])
check(
    "preview: Claude guard skips owner's Write rule",
    claude_patch["permissions"]["deny"] == ["Edit", "NotebookEdit"],
    claude_patch["permissions"].get("deny"),
)
check(
    "preview: Claude hooks",
    set(claude_patch["hooks"]) == {"SessionStart", "SessionEnd"},
    list(claude_patch.get("hooks", {})),
)
connect.apply(fake, plan)
settings = json.loads((root / ".claude/settings.json").read_text())
hook_cmd = settings["hooks"]["SessionStart"][0]["hooks"][0]["command"]
check(
    "hook command uses the checkout",
    shlex.split(hook_cmd)[:4] == ["uv", "run", "--project", str(src)]
    and hook_cmd.endswith("client_hook session-start"),
    hook_cmd,
)
check(
    "rerun: nothing left",
    connect.planned_permissions(root, src) == {},
    connect.planned_permissions(root, src),
)
# Commands: each client's shell line is a real CLI call.
for rel in (
    ".opencode/commands/unibrain-status.md",
    ".claude/commands/unibrain-start.md",
    ".gemini/commands/unibrain/status.toml",
    ".gemini/commands/unibrain/start.toml",
):
    text = (src / rel).read_text()
    if rel.endswith(".toml"):
        doc = tomllib.loads(text)
        line = re.search(r"!\{([^}]+)\}", doc["prompt"]).group(1)
        ok_shape = "description" in doc and "{{args}}" in doc["prompt"]
    else:
        line = re.search(r"!`([^`]+)`", text).group(1)
        ok_shape = text.startswith("---\ndescription:")
        if "claude" in rel:
            ok_shape = ok_shape and f"allowed-tools: Bash({line})" in text
    argv = shlex.split(line)
    code, out = cli(argv[argv.index("unibrain") + 1 :])
    d = json.loads(out)
    check(
        f"{rel}: shape and runs",
        ok_shape and argv[:4] == ["uv", "run", "--project", str(src)] and d.get("ok") is not None,
        f"ok={d.get('ok')}",
    )
# Finish onboarding, then the hooks for real.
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
envfile = t / "envfile2"
start_argv = shlex.split(hook_cmd)
start_argv = start_argv[start_argv.index("unibrain") + 1 :]
code, out = cli(
    start_argv,
    stdin='{"session_id": "conv-2", "source": "startup"}',
    env={"CLAUDE_ENV_FILE": str(envfile)},
)
m = re.search(
    r"export UNIBRAIN_SESSION=(cs_[0-9a-f]{32})", envfile.read_text() if envfile.exists() else ""
)
check("start hook: env file and note", code == 0 and m and "started" in out, out.strip())
sid = m.group(1) if m else ""
code, out = cli(["--client", "claude-code", "find", "Honesty"], env={"UNIBRAIN_SESSION": sid})
check("later call uses the exported session", json.loads(out)["ok"], "")
end_cmd = settings["hooks"]["SessionEnd"][0]["hooks"][0]["command"]
end_argv = shlex.split(end_cmd)
end_argv = end_argv[end_argv.index("unibrain") + 1 :]
code, out = cli(end_argv, stdin='{"session_id": "conv-2", "reason": "prompt_input_exit"}')
check(
    "end hook ends the session (link, no env var)",
    code == 0
    and "ended" in out
    and not (sess / sid).exists()
    and not any((sess / "links").iterdir()),
    out.strip(),
)
code, out = cli(end_argv, stdin='{"session_id": "conv-2"}')
check("end hook again: harmless", code == 0, out.strip())
# Disconnect drops the hooks (they name the checkout); a vault reset does not keep them either.
from brain.onboarding import management
from brain.secrets import terminal

terminal.interactive = lambda: True
d = management.plan("disconnect")
after = d.changes.get(root / ".claude/settings.json")
kept = json.loads(after) if after else None
check(
    "disconnect removes the session hooks, keeps the rules",
    after is not None and "hooks" not in kept and "Edit" in kept["permissions"]["deny"],
    list(kept) if kept else after,
)
v = management.plan("vault")
settings_path = root / ".claude/settings.json"
check(
    "vault reset does not keep the hooks",
    settings_path in v.changes
    and (v.changes[settings_path] is None or b"client_hook" not in v.changes[settings_path]),
    "removed" if v.changes.get(settings_path, 1) is None else "changed",
)
print(f"{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results.values() if isinstance(results, dict) else results) else 1)
