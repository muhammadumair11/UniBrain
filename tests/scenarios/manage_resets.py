"""Resets and vault deletion: the click, the backup before, and light resets that need neither."""

import contextlib
import io
import json
import shutil
import tempfile
from pathlib import Path

from brain.onboarding import management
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


def fresh(name):
    p = actions.prepare_vault(fake, t / "home" / name, "Pat", actor="ai:opencode")
    actions.decide(fake, p["id"], p["digest"], "approve", "yes", actor="ai:opencode")
    root = t / "home" / name
    if not (root / "_brain/secret-store.json").exists():
        with contextlib.suppress(ValueError):
            apply.master_password(fake)
    (root / "06 Notes").mkdir(exist_ok=True)
    (root / "06 Notes/Mine.md").write_text("---\ntype: note\ntitle: Mine\n---\nkeep?\n")
    return root


root = fresh("V")
from brain.entrypoints.cli.main import main

results = []


def check(label, ok, extra=""):
    results.append(bool(ok))
    print(("PASS" if ok else "FAIL"), label, str(extra)[:150])


def cli(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.suppress(SystemExit):
        main(["--client", "opencode", "--json", *argv])
    return json.loads(out.getvalue())


def reset(scope, words, click=None, secrets=None):
    d = cli("reset", scope) if scope != "delete" else cli("vault", "delete")
    assert d["ok"], d
    pk = d["data"]
    if click is not None:
        answers["confirm"] = [click]
    if secrets is not None:
        answers["secret"] = list(secrets)
    n = len(calls)
    r = cli(
        "--session",
        pk["resume_session"],
        "action",
        "decide",
        pk["id"],
        pk["digest"],
        "approve",
        words,
    )
    return pk, r, calls[n:]


mine = root / "06 Notes/Mine.md"
pk, r, seen = reset("vault", "yes, reset the vault", click=False)
check("preview tells about the click and backup", "Confirm click" in pk["preview"]["notice"], "")
check(
    "vault reset without click: nothing removed",
    r["ok"]
    and r["data"].get("status") == "cancelled"
    and mine.exists()
    and [c[0] for c in seen] == ["confirm"],
    r.get("data"),
)
check(
    "window summary from the engine",
    seen[0][1] == "Reset the vault to a fresh start" and seen[0][2][0] == f"Vault: {root}",
    seen[0],
)
pk, r, seen = reset("vault", "yes, reset the vault", click=True, secrets=[None])
check(
    "no backup password: nothing removed",
    r["data"].get("status") == "cancelled" and mine.exists(),
    r.get("data"),
)
pk, r, seen = reset("vault", "yes, reset the vault", click=True, secrets=["bk-1"])
made = (r.get("data") or {}).get("backup")
check(
    "click + backup: reset done, backup made",
    r["ok"]
    and not mine.exists()
    and made
    and Path(made).is_file()
    and made in management.backups(),
    made,
)
check(
    "window order: click then backup password",
    [c[0] for c in seen] == ["confirm", "secret"] and seen[1][1] == "backup-new",
    seen,
)
mine.parent.mkdir(exist_ok=True)
mine.write_text("---\ntype: note\ntitle: Mine\n---\nagain\n")
pk, r, seen = reset("vault", "yes, reset it without backup", click=True)
check(
    "without backup: no password asked, reset done",
    r["ok"]
    and not mine.exists()
    and [c[0] for c in seen] == ["confirm"]
    and seen[0][2][-1] == "No backup is made",
    seen,
)
pk, r, seen = reset("cache", "yes, clear the cache")
check("light reset needs no click", r["ok"] and seen == [], seen)
pk, r, seen = reset("delete", "yes, delete the vault", click=True, secrets=["bk-2"])
check(
    "delete vault: click, backup, folder gone",
    r["ok"] and not root.exists() and Path(r["data"]["backup"]).is_file(),
    (r.get("data") or {}).get("backup"),
)
print(f"{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results.values() if isinstance(results, dict) else results) else 1)
