"""CV import refuses records without an exact excerpt, and records that answer no factual item."""

import contextlib
import io
import json
import shutil
import tempfile
from pathlib import Path

from _check import check, finish

from brain.entrypoints.cli.main import main
from brain.onboarding.setup import actions, apply, local
from brain.onboarding.setup import env as envmod

tmp = Path(tempfile.mkdtemp(prefix="unibrain-reference-")).resolve()
source = tmp / "checkout"
(source / "docs/ai").mkdir(parents=True)
shutil.copy("docs/ai/START.md", source / "docs/ai/START.md")
fake = envmod.Env(
    platform="linux",
    home=tmp / "home",
    source=source,
    settings=tmp / "cfg/installation.json",
    system=tmp / "sys",
    which=lambda n: "/stub/obsidian" if n == "obsidian" else None,
    new_password=lambda _root: "pw",
)
(tmp / "home").mkdir()
(tmp / "cfg").mkdir()
local.config_path = lambda: fake.settings
envmod.Env.current = classmethod(lambda cls: fake)
plan = actions.prepare_vault(fake, tmp / "home/V", "Pat", actor="ai:opencode")
actions.decide(fake, plan["id"], plan["digest"], "approve", "yes", actor="ai:opencode")
apply.master_password(fake)


def cli(*argv: str) -> dict:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.suppress(SystemExit):
        main(["--client", "opencode", "--json", *argv])
    return json.loads(out.getvalue())


cases = (
    (
        "excerpt not in the CV",
        [{"type": "skill", "title": "Rust", "level": 3}],
        ["Rust"],
        "exact supporting excerpt",
    ),
    (
        "a value is not a CV fact",
        [{"type": "value", "title": "Honesty", "statement": "x"}],
        ["Python"],
        "unfinished factual",
    ),
)
for label, records, excerpts, wording in cases:
    result = cli(
        "onboarding_cv",
        "provided",
        "--source-name",
        "cv.pdf",
        "--source-text",
        "Skills: Python",
        "--records",
        json.dumps(records),
        "--excerpts",
        json.dumps(excerpts),
    )
    error = (result.get("errors") or [{}])[0]
    check(
        f"{label}: refused",
        not result["ok"] and error.get("code") == "onboarding-cv",
        error.get("code"),
    )
    check(
        f"{label}: says why and what to do",
        wording in error.get("message", "") and error.get("fix"),
        error.get("message"),
    )
check("nothing was imported", not list((tmp / "home/V").rglob("Rust*.md")))
finish()
