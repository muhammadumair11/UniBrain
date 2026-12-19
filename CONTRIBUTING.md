# Contributing to UniBrain

Use “UniBrain” (no hyphen) when referring to the product in prose, UI labels,
documentation, code comments, and descriptions. Preserve technical identifiers such as
the Python package name.

Keep account details, real notes,
private histories, and local client settings outside patches and releases.

Run these commands from the source checkout. `uv sync` installs the development group into
`.venv`, including pytest, lint and type-checking tools. The end-user installers instead create
`.brain-runtime` without development dependencies; setup alone does not install pytest. Keep
both generated environments out of release archives and source control.

```sh
uv sync
uv run unibrain doctor
uv run ruff check src tools tests
uv run ruff format --check src tools tests
uv run mypy src
uv run pytest tests
```

`pytest` runs in parallel and in random order, and also checks the repository rules (size
caps, import loops and contracts, guide command names, links); ruff enforces the complexity limits. `uv run pytest tests
-m "not scenario"` skips the slow part. Coverage gates, the search benchmark and the AI
evaluation scenarios are described in [the testing guide](docs/testing.md); known unfinished
work is in [the roadmap](docs/roadmap.md).

The `tools/capture_*.py` scripts record the engine's behaviour as reference data in
`reference/`; `tests/test_reference.py` compares a fresh capture with it, ignoring IDs, times,
temporary paths and tool versions. A change that alters a reference must be intended and
explained: re-run the capture into `reference/` and review the diff. Captures never read the
owner's machine (AI clients, settings) or bind a vault.

Keep type definitions synchronized between packaged defaults and the vault
template. Describe changes that affect setup or everyday use in the guides in `docs/guides/`.
`docs/ai/START.md` is the one source of the AI start guide (`tools/gen_guides.py` writes the
Copilot file and FOUNDATION's command list from it and the command registry). A new skill
needs no engine code: see `docs/guides/skills.md`.

Tests use temporary vaults. For the whole run, `tests/conftest.py` points HOME and the
configuration folders at a temporary folder, and fails the run if the real machine changed
(client guides and skills in the checkout, UniBrain's settings, AI client settings). Tests
never open the private window, a browser or an app (`tests/support/guards.py`); script `Env`
instead. Do not bind this checkout to personal notes to run tests. The engine gate must cover CLI, MCP and
live dashboard access. Public releases include only generic startup instructions; generated
client discovery files, machine bindings, credentials and personal vaults remain local.
