# Open work

Implementation follow-ups and release validation tasks identified after the rewrite.
Recheck each item against the release commit; this list is not a current test or CI report.

## 1. Run the online checks (Windows, Linux, macOS)

The CI workflow (`.github/workflows/ci.yml`) targets Windows, Linux and macOS. Before release,
inspect the results for the exact commit being published; workflow configuration alone does
not establish that checks passed on any platform.

- Ensure `tests/`, `reference/` and `tools/` are included in the release source; all are
  needed by the checks.
- Run CI and read the results on all three systems. Check differences in paths and line endings
  in the reference compare on Windows; fix the engine or the normalising in
  `tools/compare_reference.py`, never by accepting a broken reference.
- Done when: the workflow is green on all three, including the nightly benchmark run.

## 2. Use the ports inside the engine

`kernel/ports.py` defines the outside dependencies (vault files, lock, secret store, Git, note
vectors), each with a real adapter and an in-memory double that pass one contract suite
(`tests/contracts/`). The engine still calls `kernel/io` and the stores directly.

- Pass a `VaultStore` and `Lock` explicitly (as commands already receive the `Index` handle),
  starting with the change log and the write path, then the secret store and Git.
- Done when: feature tests can run on the in-memory doubles, and no module outside the adapters
  imports `kernel/io/fileio` or `kernel/io/lock` directly.

## 3. Run the AI evaluation scenarios

`tests/evals/scenarios.yaml` defines scenarios whose shape and routing are checked by tests.
Run the [behavior checks](testing.md#behavior-checks) for real engine outcomes and
record the model, date and results for each release. Expand the executable cases to
cover multi-turn setup and recovery. The Inspect driver runs isolated conversations through engine commands.

## 4. Deeper tests for lightly covered areas

Every command is checked for crashes, but some areas have few behaviour tests: the self-model
(portraits, mirror), the secret store through commands, attention digests and predictions,
dashboards and exports, reflection and gardening. The list, with what to test next, is in
[the testing guide](testing.md#covered-lightly-for-deeper-tests-later).

## 5. Smaller items

- **Native document assets**: implemented local import/retrieval, editions, optional text indexing,
  binary history/recovery, streaming backups and resumable encoded-archive recovery. See the
  [user guide](guides/document-assets.md).
  Cross-platform desktop smoke checks and HTTP file delivery remain release follow-ups.

- **Type migrations**: optional-field changes upgrade during edits or in reviewed batches.
  Explicit conversions use [reviewed steps](guides/managing.md). Collect recovery and cross-platform evidence before release.
- **Speed**: profile catalog scans and command-parser/schema imports on the target platform
  before optimizing. Consider caching the catalog per command and loading only the invoked
  command; publish fresh measurements rather than relying on earlier development timings.
- **Settings location**: moving installation settings to `platformdirs` was deferred until
  after the tests (owner decision); add the dependency back when it is done.
- **Routing**: when `capture` and `documents` both match ("save my passport number"), the router
  asks which skill to run; a tie-break could pick `documents` directly.
- **Manual checks**: verify the private password and Confirm windows on each supported
  desktop platform, setup on a clean machine, and the documented client integrations. Record
  client versions and outcomes. The MCP server stays isolated and optional.
