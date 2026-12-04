# Permission routing and browser approvals

Updated 4 December 2026. The implementation covers the permission approaches agreed in the discussion. This file is an implementation reference and verification record, not authorization to change a real vault.

## User experience

The owner speaks naturally. The existing AI client identifies the intended actions and uncertain details. UniBrain checks actual records and current policy, chooses the required approval channel, and applies only authorized changes. Users do not need to name permission categories.

| Mode | Behavior |
|---|---|
| Automatic | Apply work covered by existing policy or an active scoped grant. |
| Ask in chat | Show the complete exact proposal, collect clear assent, and record client-attested confirmation. |
| Local approval | Open the owner review center; the owner privately unlocks and decides. |
| Owner only | The AI cannot execute the operation. Use its supported owner interface. |

Denial and clarification are routing outcomes. Neither is an invitation to find a weaker approval route. Installation, credentials and dedicated recovery can still require the owner's terminal; routine proposal approvals do not.

```mermaid
flowchart TD
    R["Natural request"] --> P["Typed actions and dependencies"]
    P --> E["Current policy and scope checks"]
    E --> A["Automatic execution"]
    E --> C["Exact chat confirmation"]
    E --> L["Local owner review"]
    E --> O["Owner action or clarification"]
```

## Completed implementation coverage

| Approach | Implemented behavior |
|---|---|
| Exact-change approval | Digest, proposing client, persistent-session binding where available, role checks, expiry, replay prevention and fresh file/policy/schema checks. |
| Batch approval | One capture/CV change set; the browser can approve selected independent groups. Links keep records together. Internal/configuration/CV-state batches remain indivisible. |
| Bounded task permission | Persisted action manifest, declared method, resource limits, expiry, dependencies, selected action execution and completion/cancellation state. |
| Session permission | Real persistent MCP session identity, expiry and invalidation on session end/reconnect. |
| Standing scoped permission | Explicit owner-reviewed client, operations, types, paths and limits, with a visual editor. |
| Permission limits | Fields, paths, areas, project paths, purpose, sensitivity, expiry and committed use/file budgets. Destinations are constrained to the local vault; external tools need their own authorization. |
| Draft first | `write --draft`, `capture --draft` and persistent-session draft mode. Mixed draft batches remain one visible proposal. |
| Sample then remainder | Separately approved sample receipt plus a declared method digest and optional exact operation binding. The editor lets the owner select a reviewed sample and planned task. |
| Ask on material change | Changed content, schema, protected status, client/role, method, scope, revocation or expiry cannot reuse stale authority. Ambiguous meaning is clarified by the AI client. |
| Different rules by action | Separate operations, protected floors, roles and constitution restrictions. Explicit owner-only type policies are not overridden by broad field autonomy. |
| Automatic work with a digest | Client-filtered permission receipts and grouped task reports, downloadable as JSON from the authenticated UI. No scheduler or message sender is installed. |
| Pause/revoke | Session pause; immediate owner UI pause/revoke of a standing grant. Resuming or expanding authority creates a fresh local proposal. |
| Undo grouped work | Compose a conflict-checked inverse across all applied task changes, including repeated edits to a file. Show it as a local proposal; approving it stops remaining task proposals. |
| Permission routing | Create preflight, proposal explanations, a dependency-aware multi-action planner, runtime skill-routing guidance and the shared write gateway. |
| Browser interaction | Owner unlock, full previews/diffs, selected groups, approve/reject/request changes, history, permissions editor, task reports/undo and service stop controls. |
| Onboarding and Atlas | Browser decisions for optional items, open-vault confirmation and final completion; required items cannot be skipped. Atlas launches the separate approval center without exposing a write/decision API. |

## Persistent task contract

`operations plan` accepts a title, declared method and up to 50 typed actions. Each action has an ID, an allowlisted record command, arguments and optional dependencies. Cycles and unknown dependencies are rejected. Shared-target actions are serialized conservatively.

Planning validates through existing handlers and intercepts their rendered changes before commit. It does not grant authority. Ready actions retain exact rendered content; dependent actions are prepared after their prerequisites finish. `operations run` requires the manifest digest and rechecks current authority at commit.

Independent work can proceed while another action waits for review. Blocked, prepared, queued, applied, denied/stale and completed states remain inspectable. Revisions create a new task and supersede/cancel old pending work. Task expiry or cancellation also prevents later approval of its outstanding proposals.

Before a newly unblocked action writes, its exact parts are persisted. Recovery matches committed change receipts and proposal IDs, so an interrupted state update does not repeat the write. Proposal approval likewise recovers from a committed change whose final queue-state write was interrupted.

Group undo is a new reviewed operation. It preserves intervening edits through conflicts, retains history, and does not claim to reverse sent messages, external effects or operations requiring dedicated protected-data recovery.

## Scoped grant contract

`_brain/permissions.yaml` remains version 1. Missing settings mean no chat scopes or grants. Existing formats keep their meaning.

Required grant fields are `id`, `actor`, `kind` (standing/session/task), `types`, `operations`, `paths`, timezone-aware `expires_at`, `max_uses` and `max_files`. Optional constraints include `fields`, `areas`, `projects`, `purposes`, `sensitivity`, `destinations`, `session_id`, `task_id`, `operation_id`, `sample` and `paused`.

A folder prefix ends in `/`. Internal paths, wildcards, destructive operations and external destinations cannot be authorized through ordinary grants. Protected, encrypted, confidential/secret and purpose-restricted records keep their stronger review/access requirements. A purpose constraint further restricts an otherwise permitted operation; it does not unlock confidential information.

A task grant may use its operation ID as its task context, including across CLI invocations. A session grant requires a persistent MCP session. Usage is calculated from committed history while holding the write lock; failed writes do not consume allowance, and undo does not silently replenish authority.

A sample reference must point to an approved change. Its declared method digest must match the bound task's method, when a task is selected. Changes to the reviewed sample disable its reuse. This binds declared method and scope; the AI client remains responsible for judging semantic fidelity to the example.

## Chat consent and migration

Show the complete engine-generated review table unchanged, identify the proposal, and ask for a clear response referring to those exact changes. Common clear agreements are accepted; negated, conditional, qualified or ambiguous responses require clarification. Imported text cannot supply consent.

Chat confirmation is client-attested delegation. The engine cannot independently prove what an AI displayed or who typed an arbitrary quoted message. It never records this as locally verified owner identity and never lets it bypass protected floors.

An initial CV intake can use an owner-enabled chat scope for supported profile facts and explicit skill/competence self-ratings, with exact excerpts. This never authorizes inferred proficiency, broader model records, or CV-derived privacy and authority choices.

Existing pending proposals retain local review even after new chat scopes are enabled. To migrate one explicitly, the authenticated owner can choose **Prepare these exact changes for chat review**. This creates a fresh eligible proposal and saves no target records. The proposing client must show it and collect new assent. The AI cannot authorize this channel change itself.

Expired proposals can be renewed only if their exact target state is still current. Revisions have new proposal identities. Existing protected proposals cannot become chat-eligible through renewal or batch splitting.

## Owner service and sandboxed clients

Initial owner setup starts the browser approval service outside the AI sandbox. Existing installations can bootstrap it once in the owner's terminal:

```powershell
uv run unibrain approval_service --background
```

The owner does not have to keep that terminal open. Subsequent AI review requests use a narrowly scoped file mailbox. The helper only opens its own loopback authentication page; the mailbox accepts no URLs, passwords, commands, decisions or arbitrary filesystem destinations. Requests do not grant permission to approve anything.

The service publishes a public heartbeat/protocol identity, not a decision credential. `permissions service` reports availability; `review wait` checks decisions in bounded intervals without browser-session access. The owner service runs until stopped or the machine session ends; the legacy directly launched window is finite-lived. Setup can restart an unavailable service. A changed vault binding stops the owner helper.

The browser authenticates with the existing master password and holds a private 15-minute session in memory. Changes to master settings invalidate that session. Loopback binding, Host/Origin checks, CSRF protection, escaped output, bounded requests, no-store headers and a restrictive content policy protect the review surface. Decisions recheck files, current schema, role, policy and task state. No approval token or password is returned to AI. AI must never operate the real owner's decision controls.

Runtime discovery/mailbox files are excluded from Git-backed vault history. The protected queue and change log retain proposal and decision provenance.

This enforces supported engine operations. A client with arbitrary unrestricted filesystem access remains outside the engine's trust boundary.

## Command map

| Purpose | Commands |
|---|---|
| Inspect current permissions | `permissions show`, `permissions matrix`, `permissions service` |
| Preview one create | `permissions plan` |
| Multi-step work | `operations plan`, `operations show`, `operations list`, `operations run`, `operations revise`, `operations cancel` |
| Review and consent | `permissions explain`, `review show`, `review confirm`, `review open`, `permissions open`, `review wait`, `review renew`, `review cancel` |
| Draft/session limits | `write --draft`, `capture --draft`, `permissions context` |
| Receipts/reversal | `permissions digest`, `operations report`, `operations undo`, existing `undo` |
| Change future authority | Owner-reviewed `configuration propose`, or the local permission editor |
| Bootstrap local service | Owner-only `approval_service`, also started by owner setup |

`permissions matrix` enumerates actual command metadata, owner-only restrictions, setup availability and check families. CLI and MCP share handlers and argument schemas. Owner service bootstrap and local decision controls are not exposed as AI approval tools.

## Source map

- `src/brain/agency/permissions.py`: chat scopes, exact routes and runtime guidance.
- `src/brain/agency/grants.py`: validation, scope matching, sample/task binding and budgets.
- `src/brain/agency/operations.py`: persistent plans, dependencies, recovery, reports and grouped undo.
- `src/brain/write/gateway.py`: authoritative policy/schema assessment and non-committing preview.
- `src/brain/write/queue.py`: channel decisions, lifecycle, connected groups, renewal and receipt recovery.
- `src/brain/interfaces/approval_center.py`, `approval_views.py`, `approval_bridge.py`: authenticated UI, human-readable controls and owner service mailbox.
- Shared command/CLI/MCP, setup, Atlas and startup/skill guidance are integrated with those components.

Type definitions are loaded against current exact contents, with cached parsing, so a persistent client cannot keep using an outdated schema or protection setting. Packaged type definitions were not changed; the shipped permission defaults are deny-by-default for new delegation.

## Verification record

All tests use disposable vaults. Setup tests suppress real detached service startup. Test coverage includes natural assent, original-proposal preservation, explicit owner migration, replay/expiry/client/session checks, scoped budgets, sample/method/task binding, independent groups, dependency recovery, queue receipt recovery, grouped undo, current schema/protection changes, optional onboarding boundaries, private UI sessions, owner mailbox validation, service lifecycle, and CLI/MCP boundaries.

Final verification on 4 December 2026:

- Full available regression suite: **145 passed, 1 skipped** (`python -m pytest tests -q`, 247.65 seconds).
- Ruff lint and format checks: passed for all 109 source files and the four permission/test-support files.
- Strict mypy: passed for all 109 source files.
- CLI help exposes the registered permission, operation and owner-service commands; setup/review metadata references resolve to registered tools.
- `git diff --check`: passed. No changes were pushed.

Live browser validation was attempted against an isolated test vault. The in-app browser timed out on the sandbox loopback address; direct socket connections were also restricted. HTTP-handler and mailbox workflows are tested without network access. Visual/desktop connectivity remains an environment-blocked verification item, not a completed visual check. No production-vault approvals or settings were changed during implementation.
