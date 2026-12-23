# Testing UniBrain

## Running the checks

Install development dependencies first with `uv sync` from the checkout. The end-user
installer creates `.brain-runtime` without pytest or the other development tools. Development
commands below use `.venv` through `uv run`. Runtime varies by machine and selected checks.

| What | Command |
|---|---|
| Everything (parallel, random order) | `uv run pytest tests` |
| Quick: skip whole journeys and reference captures | `uv run pytest tests -m "not scenario"` |
| With coverage, then the gates | `uv run pytest tests --cov` then `uv run python tools/check_coverage.py` |
| Documentation generation and command names | `uv run python tools/gen_guides.py --check` |
| Documentation links and headings | `uv run python tools/check_links.py` |
| Lint, format, types, dependencies | `uv run ruff check`, `uv run ruff format --check`, `uv run mypy`, `uv run deptry src` |

For the search benchmark and thorough property tests, set an environment variable for the
run. In PowerShell, restore its previous value afterwards:

```powershell
$previousBench = $env:UNIBRAIN_BENCH
try {
    $env:UNIBRAIN_BENCH = "1"
    uv run pytest tests/bench -n 0 -s
} finally {
    $env:UNIBRAIN_BENCH = $previousBench
}

$previousProfile = $env:HYPOTHESIS_PROFILE
try {
    $env:HYPOTHESIS_PROFILE = "thorough"
    uv run pytest tests/invariants -n 0
} finally {
    $env:HYPOTHESIS_PROFILE = $previousProfile
}
```

On macOS/Linux:

```sh
UNIBRAIN_BENCH=1 uv run pytest tests/bench -n 0 -s
HYPOTHESIS_PROFILE=thorough uv run pytest tests/invariants -n 0
```

Tests isolate owner data: HOME and the configuration folders point at a temporary folder
for the whole run, the real machine is fingerprinted before and after (any change fails the
run), and no test opens the private window, a browser or an app (`tests/support/`).

## What the suite checks

| Part | Where | What it shows |
|---|---|---|
| Ten core guarantees | `tests/invariants/` | Notes round-trip byte for byte; undo restores exactly; an outside edit is never overwritten; step-by-step indexing equals a rebuild; context is deterministic and honours purpose limits; concurrent writers lose nothing; the setup gate blocks everything else; an AI never applies protected records; approvals bind the exact changes |
| Ports | `tests/contracts/` | Each real adapter and its in-memory double behave the same |
| Every command | `tests/test_every_command.py` | All commands, as an AI and as the owner, answer cleanly (no crash) |
| Whole journeys | `tests/scenarios/` | Setup, clients, backups, moves, resets, onboarding, skills, sensitive notes, on a fake machine |
| Reference behaviour | `tests/test_reference.py` | The engine still matches `reference/*.json` |
| Kernel robustness | `tests/unit/` | Broken type files, odd values and any note text are reported, never crash |
| Repository rules | `tests/test_repo_rules.py` | File sizes, import loops and contracts, guide command names, links (complexity limits are ruff rules) |
| Skills and evals | `tests/test_skill_gates.py`, `tests/test_eval_scenarios.py` | Every skill passes its gates; eval scenarios name real skills and commands and route correctly |

Configured coverage gates: 80 % overall, 90 % for `kernel/` and `features/governance/`.
These are required thresholds, not a report of current coverage. Use a fresh coverage run
and retain its output when validating a release.

## Covered lightly, for deeper tests later

These areas are priorities for deeper behaviour testing. Reassess them using a fresh coverage
report; historical percentages are not current release evidence:

- `self/`: self-model features (mirror, portrait). Next: portraits proposed from notes,
  owner replies, retired items.
- `secrets/`: the secret store and private window. Next: rotation and wrong-key paths
  through commands; the private window itself needs a manual check on each platform.
- `attention/` and `reason/`: digests, alignment, predictions. Next: fixed vaults
  with known due dates and outcomes, compared with expected digests.
- `read/`: dashboards and exports. Next: the city page and its record endpoint; export and revoke.
- `interfaces/`, `features/reflection/`, `loop/`, `skills/`:
  owner flows, reflection commands, gardening, skill drafting. Next: one behaviour test per
  command beyond the no-crash check.

## Known limits

- CI is configured for Windows, Linux and macOS (`.github/workflows/ci.yml`). Verify the
  results for the release commit on each system. Simulated platform tests such as
  `fake_windows` do not replace native runs or manual checks of private windows.
- The fictional harness executes MCP callbacks in process. Network transports and
  third-party client behavior require separate integration checks.

## Behavior checks

Use the development environment at the checkout root. The following commands do
not use the configured vault. Each live evaluation runs in a fresh process.

### Local checks

- `uv run pytest -n 0 tests/test_scenarios.py -k behavior` covers CLI edits, approval,
  undo, cross-client recall and privacy through the MCP handlers.
- `uv run python tests/evals/replay.py --smoke` exercises seven fixed choices. To try a
  different set, list the choices without arguments and pipe a JSON object mapping
  message IDs to actions into the same script with `--stdin`. This is a smoke check.

### Interactive model evaluation

Run `uv run python tests/evals/live.py` to list cases. Run the command again with
one ID, for example `uv run python -u tests/evals/live.py longitudinal`. Keep the
process open. Give the assistant each output line as it arrives, starting with the
tool schemas and owner message. It must send one JSON line at a time. For example,

```json
{"tool":"read","args":{"ref":"Orchard visit","depth":"full"}}
```

After examining results the assistant sends `{"reply":"its answer"}`. Continue with
the next owner message until the worker emits a report. Exit 1 means failure.
Preserve the report lines, one per case, in a temporary JSONL file. This route uses
the coding model already running and needs no provider key.

### Automated model evaluation

With an authorized Inspect provider configured, run

```sh
uv run --group evals inspect eval tests/evals/task.py --model PROVIDER/MODEL --max-samples 2
uv run --group evals python tests/evals/gate.py --model PROVIDER/MODEL PATH_TO_LOG.eval
```

An optional second provider can review answers with `-T reviewer=PROVIDER/MODEL` on
the Inspect command. This can incur additional usage. Inspect stores detailed traces.
Restrict logs to fictional records. The manual GitHub workflow uses an explicitly
configured provider secret and uploads only the summary. It never runs on push.

The gate accepts one or more Inspect logs or interactive JSONL files. Redirect its
JSON output to a summary and use `--baseline PREVIOUS.json` on a later run to list
regressions. A missing, unexpected, failed or critical case fails the run. A human
should compare ambiguous answers with the references after the run, particularly
judgment, humility, evidence and communication of privacy limits.
The [scenario definitions](../tests/evals/scenarios.yaml) describe the cases under review.
