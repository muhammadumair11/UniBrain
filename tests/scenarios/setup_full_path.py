"""From a computer without Obsidian to 'setup complete', on a fake machine, through the AI path."""

import hashlib
import json
import shutil
import tempfile
from pathlib import Path

REPO = Path.cwd()
from brain.onboarding import gate
from brain.onboarding.setup import actions, apply, local
from brain.onboarding.setup.env import Env
from brain.onboarding.setup.flow import status

results = {}


def check(label, cond, extra=""):
    results[label] = bool(cond)
    print(("PASS " if cond else "FAIL ") + label, extra)


def fp():
    home = Path.home()
    files = [REPO / n for n in ("AGENTS.md", "CLAUDE.md", "GEMINI.md")] + [
        home / ".codex/config.toml",
        home / "Library/Application Support/Claude/claude_desktop_config.json",
    ]
    h = [hashlib.md5(p.read_bytes()).hexdigest() if p.exists() else None for p in files]
    skills = sorted(str(p) for p in (REPO / ".agents/skills").rglob("*")) + sorted(
        str(p) for p in (REPO / ".claude/skills").rglob("*")
    )
    claude = (home / ".claude.json").read_text() if (home / ".claude.json").exists() else ""
    return h, len(skills), claude.count("unibrain_"), local.config_path().exists()


before = fp()
with tempfile.TemporaryDirectory(prefix="unibrain-reference-") as t:
    t = Path(t).resolve()
    real_config = local.config_path

    def machine(name, *, brew=True):
        home = t / name / "home"
        (home / "Documents").mkdir(parents=True)
        source = t / name / "checkout"
        (source / "docs/ai").mkdir(parents=True)
        shutil.copy(REPO / "docs/ai/START.md", source / "docs/ai/START.md")
        (source / "AGENTS.md").write_text("Owner's own notes.\n")
        tools = (
            {"brew": "/stub/brew", "claude": "/stub/claude", "opencode": "/stub/opencode"}
            if brew
            else {}
        )
        env = Env(
            platform="darwin",
            home=home,
            source=source,
            settings=t / name / "cfg/install.json",
            system=t / name / "system",
            which=lambda n: tools.get(n),
            open_url=lambda u: None,
            new_password=lambda root: "reference-only-password",
        )
        local.config_path = lambda: env.settings  # the gate reads the binding through here
        Env.current = classmethod(lambda cls: env)  # every lookup lands on the fake machine
        return env

    env = machine("full")
    st = status(env)
    check(
        "no Obsidian: owner step with brew command",
        st["next_step"] == "obsidian-install"
        and "brew install --cask obsidian" in st["next_action"],
        st["next_action"][:90],
    )
    app = env.system / "Applications/Obsidian.app/Contents/MacOS/Obsidian"
    app.parent.mkdir(parents=True)
    app.write_text("stub")
    st = status(env)
    check("after install: vault choice next", st["next_step"] == "vault-choice", st["next_step"])
    p = actions.prepare_vault(env, env.home / "Documents/Brain", "Pat", actor="ai:opencode")
    actions.decide(env, p["id"], p["digest"], "approve", "yes", actor="ai:opencode")
    apply.master_password(env)
    st = status(env)
    check("then client connect", st["next_step"] == "client-connect", st["next_step"])
    root = env.bound_vault()
    p = actions.prepare_connect(env, permissions=True, actor="ai:opencode")
    pv = p["preview"]
    check(
        "preview names guides and rules",
        pv["guides"]["AGENTS.md"] == "add below"
        and set(pv["ask_before_send"])
        == {".claude/settings.json", "opencode.json", ".gemini/settings.json"},
        json.dumps(pv["guides"]),
    )
    check(
        "plan changed nothing",
        "UniBrain initialization" not in (env.source / "AGENTS.md").read_text()
        and not (root / "opencode.json").exists(),
    )
    (env.source / "AGENTS.md").write_text("Owner edited after preview.\n")
    try:
        actions.decide(env, p["id"], p["digest"], "approve", "yes", actor="ai:opencode")
        check("refuses guide edited after preview", False)
    except actions.SetupRefused:
        check("refuses guide edited after preview", True)
    p = actions.prepare_connect(env, permissions=True, actor="ai:opencode")
    r = actions.decide(env, p["id"], p["digest"], "approve", "Yes please", actor="ai:opencode")
    agents = (env.source / "AGENTS.md").read_text()
    check(
        "guides written, owner text kept",
        agents.startswith("Owner edited after preview.")
        and "UniBrain initialization" in agents
        and (env.source / "GEMINI.md").exists(),
    )
    check("skills copied to checkout", (env.source / ".agents/skills").is_dir())
    check(
        "rules written in vault",
        "ask" in (root / "opencode.json").read_text() and (root / ".claude/settings.json").exists(),
        json.dumps(r["ask_before_send"]),
    )
    st = status(env)
    doctor = next(s for s in st["steps"] if s["id"] == "doctor")
    check(
        "doctor done, warnings only",
        doctor["state"] == "done",
        [w["name"] for w in doctor["facts"]["warnings"]],
    )
    check(
        "setup complete", st["complete"] and st["next_step"] == "onboarding", st["next_action"][:70]
    )
    stage = gate.status(root, index=None)["stage"]
    check(
        "complete implies gate onboarding/ready",
        st["complete"] and stage in {"onboarding", "ready"},
        stage,
    )
    # Declining the rules also finishes the step.
    env2 = machine("decline")
    app = env2.system / "Applications/Obsidian.app/Contents/MacOS/Obsidian"
    app.parent.mkdir(parents=True)
    app.write_text("stub")
    p = actions.prepare_vault(env2, env2.home / "V", "Pat", actor="owner")
    actions.decide(env2, p["id"], p["digest"], "approve", "yes", actor="owner")
    apply.master_password(env2)
    p = actions.prepare_connect(env2, permissions=False, actor="owner")
    check("declined preview says so", p["preview"]["ask_before_send"] is None)
    actions.decide(env2, p["id"], p["digest"], "approve", "yes", actor="owner")
    st = status(env2)
    check(
        "declined rules: complete, nothing in vault",
        st["complete"] and not (env2.bound_vault() / "opencode.json").exists(),
        st["next_step"],
    )
    stage = gate.status(env2.bound_vault(), index=None)["stage"]
    check("gate agrees after decline", stage in {"onboarding", "ready"}, stage)
    # A damaged doctor result blocks: break the manifest version.
    m = env2.bound_vault() / "_brain/manifest.json"
    m.write_text("not json")
    st = status(env2)
    doc = next(s for s in st["steps"] if s["id"] == "doctor")
    check(
        "doctor problem blocks completion",
        doc["state"] != "done" and not st["complete"],
        doc["state"],
    )
    # No package manager: download page only.
    env3 = machine("bare", brew=False)
    st = status(env3)
    check(
        "no brew: download page",
        "obsidian.md/download" in st["next_action"] and "brew" not in st["next_action"],
    )
    local.config_path = real_config
after = fp()
check(
    "real guides, skills, client configs and settings untouched",
    before == after,
    f"{before} {after}" if before != after else "",
)
print(f"\n{sum(results.values())}/{len(results)} passed")
raise SystemExit(0 if all(results.values() if isinstance(results, dict) else results) else 1)
