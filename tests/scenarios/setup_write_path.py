"""Smoke-test the AI setup path on a fake machine against reference/setup.json."""

import hashlib
import json
import sys
import tempfile
from pathlib import Path

REPO = Path.cwd()
sys.path.insert(0, str(REPO / "tools"))
from capture_setup import PASSWORD, _tree
from compare_reference import normalise

from brain.onboarding import gate
from brain.onboarding.setup import actions, apply, discovery, guides
from brain.onboarding.setup import local as installation
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.flow import status

ref = json.loads((REPO / "reference/setup.json").read_text(encoding="utf-8"))
real_cfg = installation.config_path().parent


def fingerprint():
    files = sorted(real_cfg.rglob("*")) if real_cfg.exists() else []
    return (
        hashlib.sha256((REPO / "AGENTS.md").read_bytes()).hexdigest()[:12],
        [str(p) for p in files],
        [p.stat().st_mtime for p in files if p.is_file()],
    )


before = fingerprint()
results = {}


def check(label, cond, extra=""):
    results[label] = bool(cond)
    print(("PASS " if cond else "FAIL ") + label, extra)


with tempfile.TemporaryDirectory(prefix="unibrain-reference-") as t:
    t = Path(t).resolve()
    # Guard: anything still reaching installation.config_path lands in the sandbox too.
    installation.config_path = lambda: t / "guard/installation.json"
    pw = {"value": PASSWORD}

    def env_for(name):
        home = t / name / "home"
        home.mkdir(parents=True)
        return Env(
            platform="darwin",
            home=home,
            source=t / "source",
            settings=t / name / "config/install.json",
            system=t / "system",
            which=lambda n: "/stub/obsidian" if n == "obsidian" else None,
            open_url=lambda url: None,
            new_password=lambda root: pw["value"],
        )

    (t / "source").mkdir()
    # 1. Create through the AI path.
    env = env_for("create")
    folder = env.home / "Documents/UniBrain"
    st = status(env)
    check("status asks for the vault first", st["next_step"] == "vault-choice", st["next_action"])
    packet = actions.prepare_vault(env, folder, "Reference Owner", actor="ai:opencode")
    check(
        "plan changes nothing",
        not folder.exists() and env.bound_vault() is None,
        packet["preview"]["mode"],
    )
    for words, why in (("maybe later", "hedged"), ("yes but not now", "qualified"), ("", "empty")):
        try:
            actions.decide(
                env, packet["id"], packet["digest"], "approve", words, actor="ai:opencode"
            )
            check(f"refuses {why} assent", False)
        except actions.SetupRefused:
            check(f"refuses {why} assent", True)
    try:
        actions.decide(env, packet["id"], packet["digest"], "approve", "yes", actor="ai:other")
        check("refuses another client", False)
    except actions.SetupRefused:
        check("refuses another client", True)
    try:
        actions.decide(env, packet["id"], "0" * 64, "approve", "yes", actor="ai:opencode")
        check("refuses wrong digest", False)
    except actions.SetupRefused:
        check("refuses wrong digest", True)
    try:
        actions.decide(
            env, "a_" + "0" * 32, packet["digest"], "approve", "yes", actor="ai:opencode"
        )
        check("refuses chat-action ids", False)
    except ValueError as e:
        check("refuses chat-action ids", "Invalid setup action" in str(e))
    result = actions.decide(
        env, packet["id"], packet["digest"], "approve", "Yes, go ahead", actor="ai:opencode"
    )
    check(
        "approve creates and binds",
        result["applied"] and env.bound_vault() == folder.resolve(),
        result["mode"],
    )
    try:
        actions.decide(env, packet["id"], packet["digest"], "approve", "yes", actor="ai:opencode")
        check("a decision is used once", False)
    except actions.SetupRefused:
        check("a decision is used once", True)
    st = status(env)
    check("next is the password", st["next_step"] == "master-password", st["next_action"])
    guard = installation.config_path
    installation.config_path = lambda: env.settings
    stage = gate.status(folder, index=None, env=env)["stage"]
    installation.config_path = guard
    check("gate says password", stage == "password", stage)
    pw["value"] = None
    r = apply.master_password(env)
    check(
        "cancelled password sets nothing",
        r["cancelled"] and not (folder / "_brain/secrets/master.json").exists(),
    )
    pw["value"] = PASSWORD
    r = apply.master_password(env)
    check("password set privately", r["set"])
    try:
        apply.master_password(env)
        check("refuses a second password", False)
    except ValueError:
        check("refuses a second password", True)
    st = status(env)
    check("then client connection (part 3)", st["next_step"] == "client-connect", st["next_step"])
    new = {
        k: v
        for k, v in _tree(folder).items()
        if not k.startswith("_brain/changelog")
        and "onboarding/decisions" not in k
        and not k.startswith((".claude/", ".agents/"))
    }
    old = ref["trees"]["create"]
    missing, extra = sorted(set(old) - set(new)), sorted(set(new) - set(old))
    differ = [k for k in set(old) & set(new) if normalise(old[k]) != normalise(new[k])]
    check(
        "same files as the old create",
        not missing and not differ,
        f"missing={missing} extra={extra[:5]} differ={differ[:5]}",
    )
    # 2. Adopt.
    env = env_for("adopt")
    existing = env.home / "Documents/Notes"
    (existing / ".obsidian").mkdir(parents=True)
    (existing / ".obsidian/app.json").write_text('{"keep": true}\n')
    (existing / "My note.md").write_text("Keep me.\n")
    p = actions.prepare_vault(env, existing, "Reference Owner", actor="owner")
    check(
        "adopt preview lists files",
        p["preview"]["mode"] == "adopt" and p["preview"]["adds"] > 80,
        p["preview"]["adds"],
    )
    (existing / "Late note.md").write_text("added after the preview\n")
    try:
        actions.decide(env, p["id"], p["digest"], "approve", "yes", actor="owner")
        check("refuses when the folder changed", False)
    except actions.SetupRefused as e:
        check("refuses when the folder changed", True, str(e)[:50])
    (existing / "Late note.md").unlink()
    p = actions.prepare_vault(env, existing, "Reference Owner", actor="owner")
    actions.decide(env, p["id"], p["digest"], "approve", "yes", actor="owner")
    apply.master_password(env)
    after = _tree(existing)
    added = {
        k: v
        for k, v in after.items()
        if k not in ("My note.md", ".obsidian/app.json")
        and not k.startswith((".claude/", ".agents/", "_brain/changelog"))
    }
    oldadd = ref["trees"]["adopt_added"]
    check(
        "adopt plus password adds exactly what the old adopt added",
        set(added) == set(oldadd)
        and all(normalise(oldadd[k]) == normalise(added[k]) for k in oldadd),
        f"{sorted(set(added) ^ set(oldadd))[:6]}",
    )
    check(
        "adopt keeps notes and settings",
        after["My note.md"] == "Keep me.\n" and after[".obsidian/app.json"] == '{"keep": true}\n',
    )
    # 3. Refusals.
    env2 = env_for("refuse")
    for bad, why in (
        (Path("relative/path"), "relative"),
        (t / "source/inside", "inside checkout"),
        (env2.home, "home folder"),
    ):
        try:
            actions.prepare_vault(env2, bad, "X", actor="owner")
            check(f"refuses {why}", False)
        except ValueError as e:
            check(f"refuses {why}", True, str(e)[:45])
    plain = env2.home / "plain"
    plain.mkdir()
    (plain / "x.txt").write_text("x")
    try:
        actions.prepare_vault(env2, plain, "X", actor="owner")
        check("refuses a plain folder", False)
    except ValueError:
        check("refuses a plain folder", True)
    try:
        actions.prepare_vault(env2, env2.home / "new", " ", actor="owner")
        check("needs the owner's name", False)
    except ValueError:
        check("needs the owner's name", True)
    env.write_settings({})  # adopt env is bound
    try:
        actions.prepare_vault(env, env.home / "Other", "X", actor="owner")
        check("refuses a second vault", False)
    except ValueError as e:
        check("refuses a second vault", "already has a vault" in str(e))
    r = (
        actions.decide(
            env2,
            actions.prepare_vault(env2, env2.home / "n2", "X", actor="owner")["id"],
            "x",
            "reject",
            "no thanks",
            actor="owner",
        )
        if False
        else None
    )
    p = actions.prepare_vault(env2, env2.home / "n2", "X", actor="owner")
    r = actions.decide(env2, p["id"], p["digest"], "reject", "no thanks", actor="owner")
    check("reject changes nothing", r["status"] == "reject" and not (env2.home / "n2").exists())
    # 4. The old wizard finishes a vault the new path left without a password.
    from capture_setup import Script

    from brain.interfaces import setup_wizard
    from brain.interfaces.interaction import Owner
    from brain.onboarding.setup import env as setup_env

    env3 = env_for("old")
    v3 = env3.home / "V"
    p = actions.prepare_vault(env3, v3, "Reference Owner", actor="owner")
    actions.decide(env3, p["id"], p["digest"], "approve", "yes", actor="owner")
    installation.config_path = lambda: env3.settings
    discovery.obsidian_app = lambda *_: "/stub/obsidian"
    guides.provision = lambda *_: None
    setup_env.open_url = lambda url: None
    (v3 / "_brain/owner.json").unlink()
    out = setup_wizard.run_setup(
        {"rebind": False, "obsidian": None, "path": None},
        Owner(Script(["Reference Owner", PASSWORD, PASSWORD])),
    )
    check(
        "old wizard finishes it",
        out["ok"]
        and out["data"]["stage"] == "onboarding"
        and (v3 / "_brain/secrets/master.json").exists(),
        out["data"].get("stage"),
    )
after = fingerprint()
check("real settings and AGENTS.md untouched", before == after)
print(f"\n{sum(results.values())}/{len(results)} passed")
raise SystemExit(0 if all(results.values() if isinstance(results, dict) else results) else 1)
