"""One CLI call in its own process, against the fake machine named in argv[1]."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support import guards

guards.install()
from brain.onboarding.setup import env as envmod
from brain.onboarding.setup import local

base = Path(sys.argv[1])
fake = envmod.Env(
    platform="linux",
    home=base / "home",
    source=base / "checkout",
    settings=base / "cfg/installation.json",
    system=base / "sys",
    which=lambda n: "/stub/obsidian" if n == "obsidian" else None,
)
local.config_path = lambda: fake.settings
envmod.Env.current = classmethod(lambda cls: fake)
from brain.entrypoints.cli.main import main

sys.exit(main(["--client", "opencode", "--json", *sys.argv[2:]]))
