# Contributing to Uni-Brain

Keep account details, real notes,
private histories, and local client settings outside patches and releases.

```sh
uv sync
uv run unibrain doctor
uv run ruff check src
uv run ruff format --check src
uv run mypy
uv run pytest tests
```

Keep type definitions synchronized between packaged defaults and the vault
template. Describe changes that affect setup or everyday use in the public guides.

Initialization tests use temporary vaults and patched local settings. Do not bind this
checkout to personal notes to run tests. The engine gate must cover CLI, MCP and live
dashboard access. Public releases include only generic startup instructions; generated
client discovery files, machine bindings, credentials and personal vaults remain local.
