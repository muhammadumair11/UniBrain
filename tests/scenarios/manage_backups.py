"""Backups through chat: create, restore and delete, with the click and the backup password."""

import contextlib
import io
import json
import shutil
import tempfile
from pathlib import Path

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


fake = envmod.Env(
    platform="linux",
    home=t / "home",
    source=src,
    settings=t / "cfg/installation.json",
    system=t / "sys",
    which=lambda n: "/stub/obsidian" if n == "obsidian" else None,
    new_password=lambda r: "pw-for-checks-only",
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
from brain.entrypoints.cli.main import main

results = []


def check(label, ok, extra=""):
    results.append(bool(ok))
    print(("PASS" if ok else "FAIL"), label, str(extra)[:160])


def cli(*argv, client="opencode"):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.suppress(SystemExit):
        main([*(["--client", client] if client else []), "--json", *argv])
    return json.loads(out.getvalue())


def decide(packet, choice="approve", words="yes, go ahead", client="opencode"):
    return cli(
        "manage_decide",
        packet["id"],
        "--digest",
        packet["digest"],
        "--decision",
        choice,
        "--confirmation",
        words,
        client=client,
    )


d = cli("manage_status")
check(
    "status",
    d["ok"] and d["data"]["vault"] == str(root) and d["data"]["backups"] == [],
    d["data"].get("stage"),
)
out = t / "out"
out.mkdir()
archive = out / "pat.brain-backup"
d = cli("manage_plan", "backup-create", "--destination", str(archive))
pk = d["data"]
check(
    "plan create: preview, no prompt yet",
    d["ok"] and pk["preview"]["file"] == str(archive) and calls == [],
    pk["preview"]["operation"],
)
check("other client cannot decide", not decide(pk, client="claude-code")["ok"])
answers["secret"] = [None]
d = decide(pk)
check(
    "create cancelled in window: nothing made",
    d["ok"] and d["data"]["status"] == "cancelled" and not archive.exists(),
)
check(
    "window asked for a new backup password about the file",
    calls[-1] == ("secret", "backup-new", str(archive)),
    calls[-1],
)
check("used decision cannot be reused", not decide(pk)["ok"])
d = cli("manage_plan", "backup-create", "--destination", str(archive))
pk = d["data"]
answers["secret"] = ["backup-pw-1"]
d = decide(pk)
check(
    "create applied and registered",
    d["ok"]
    and archive.is_file()
    and cli("manage_status")["data"]["backups"] == [{"path": str(archive), "exists": True}],
    d["data"].get("status"),
)
check(
    "create over an existing file refused",
    not cli("manage_plan", "backup-create", "--destination", str(archive))["ok"],
)
inside = cli("manage_plan", "backup-create", "--destination", str(root / "x.brain-backup"))
check("backup inside the vault refused", not inside["ok"])
# Stale: the file appears between preview and decision.
other = out / "other.brain-backup"
pk = cli("manage_plan", "backup-create", "--destination", str(other))["data"]
other.write_text("x")
d = decide(pk)
check(
    "changed after preview refused",
    not d["ok"] and "changed" in d["errors"][0]["message"],
    d["errors"][0]["message"] if not d["ok"] else "",
)
# Restore.
restored = t / "home/Restored"
pk = cli("manage_plan", "backup-restore", "--archive", str(archive), "--folder", str(restored))[
    "data"
]
n = len(calls)
answers["confirm"] = [False]
d = decide(pk)
check(
    "restore: no click, nothing restored, no password asked",
    d["ok"]
    and d["data"]["status"] == "cancelled"
    and not restored.exists()
    and [c[0] for c in calls[n:]] == ["confirm"],
)
check(
    "confirm window shows engine summary",
    calls[n][1] == "Restore an encrypted backup"
    and calls[n][2] == (f"Restore backup: {archive}", f"Into new folder: {restored}"),
    calls[n],
)
pk = cli("manage_plan", "backup-restore", "--archive", str(archive), "--folder", str(restored))[
    "data"
]
answers["confirm"] = [True]
answers["secret"] = ["wrong"]
d = decide(pk)
check(
    "wrong backup password: readable failure",
    not d["ok"] and d["errors"][0]["code"] == "secret-store",
    d["errors"][0]["message"] if not d["ok"] else "",
)
pk = cli("manage_plan", "backup-restore", "--archive", str(archive), "--folder", str(restored))[
    "data"
]
answers["confirm"] = [True]
answers["secret"] = ["backup-pw-1"]
d = decide(pk)
check(
    "restore applied into new folder",
    d["ok"]
    and (restored / "_brain/manifest.json").is_file()
    and "vault-move" in d["data"]["next_action"],
)
check(
    "restore into a non-empty folder refused",
    not cli("manage_plan", "backup-restore", "--archive", str(archive), "--folder", str(restored))[
        "ok"
    ],
)
link = out / "link.brain-backup"
try:
    link.symlink_to(archive)
except OSError as exc:
    if getattr(exc, "winerror", None) != 1314:
        raise
    print("SKIP backup symlink checks: Windows requires a symlink privilege")
else:
    check(
        "restore from a link refused",
        not cli(
            "manage_plan", "backup-restore", "--archive", str(link), "--folder", str(t / "home/R2")
        )["ok"],
    )
    check(
        "delete via link refused",
        not cli("manage_plan", "backup-delete", "--archive", str(link))["ok"],
    )
# Delete.
check(
    "delete unregistered refused",
    not cli("manage_plan", "backup-delete", "--archive", str(other))["ok"],
)
pk = cli("manage_plan", "backup-delete", "--archive", str(archive))["data"]
check(
    "reject decision: nothing",
    decide(pk, "reject", "no, keep it")["data"]["applied"] is False and archive.exists(),
)
pk = cli("manage_plan", "backup-delete", "--archive", str(archive))["data"]
answers["confirm"] = [False]
d = decide(pk)
check("delete without click: kept", d["data"]["status"] == "cancelled" and archive.exists())
pk = cli("manage_plan", "backup-delete", "--archive", str(archive))["data"]
answers["confirm"] = [True]
d = decide(pk)
check("delete with click: removed", d["ok"] and not archive.exists())
check(
    "vague assent refused",
    not cli(
        "manage_decide",
        cli("manage_plan", "backup-create", "--destination", str(out / "z.brain-backup"))["data"][
            "id"
        ],
        "--digest",
        "x",
        "--decision",
        "approve",
        "--confirmation",
        "ok",
    )["ok"],
)
print(f"{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results.values() if isinstance(results, dict) else results) else 1)
