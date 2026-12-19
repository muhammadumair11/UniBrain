"""A fake machine with a vault ready to begin onboarding, and a CLI helper.

Importing this module sets the machine up for the rest of the process: ``ROOT`` is the vault,
``cli(...)`` runs one CLI call as OpenCode and returns its JSON envelope.
"""

import contextlib
import io
import json
import shutil
import sys
import tempfile
from pathlib import Path

from brain.agency.safeguards import FEATURES
from brain.app.bus import dispatch
from brain.app.session import Session
from brain.entrypoints.cli.main import main
from brain.onboarding.setup import actions, apply, local
from brain.onboarding.setup import env as envmod

TMP = Path(tempfile.mkdtemp(prefix="unibrain-reference-")).resolve()
_source = TMP / "checkout"
(_source / "docs/ai").mkdir(parents=True)
shutil.copy("docs/ai/START.md", _source / "docs/ai/START.md")
FAKE = envmod.Env(
    platform=sys.platform,
    home=TMP / "home",
    source=_source,
    settings=TMP / "cfg/installation.json",
    system=TMP / "sys",
    which=lambda n: "/stub/obsidian" if n == "obsidian" else None,
    new_password=lambda _root: "pw",
)
(TMP / "home").mkdir()
(TMP / "cfg").mkdir()
local.config_path = lambda: FAKE.settings
envmod.Env.current = classmethod(lambda cls: FAKE)  # type: ignore[assignment]
_plan = actions.prepare_vault(FAKE, TMP / "home/V", "Pat", actor="ai:opencode")
actions.decide(FAKE, _plan["id"], _plan["digest"], "approve", "yes", actor="ai:opencode")
apply.master_password(FAKE)
ROOT = TMP / "home/V"
OWNER = Session(ROOT, "owner")
_STEPS = [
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
]


def finish_onboarding():
    for name, args in _STEPS:
        result = dispatch(OWNER, name, args)
        assert result["ok"], (name, result["errors"])


def cli(*argv: str) -> dict:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.suppress(SystemExit):
        main(["--client", "opencode", "--json", *argv])
    return json.loads(out.getvalue())
