<!-- Generated from docs/ai/START.md by tools/gen_guides.py. Edit that file instead. -->
# Start UniBrain

This project uses the AI already provided by the client. No model API key is required.
First check setup with the installed `.brain-runtime` executable when present; otherwise run
`uv run unibrain setup_status` from the source checkout. If `uv` or the dependencies
are missing, run `./setup.command` (macOS/Linux) or `setup.cmd` (Windows) in your own shell
after the owner says yes in chat: it installs `uv` if needed and the dependencies, then exits.
After using the installer, replace `uv run unibrain` in examples with
`.\.brain-runtime\Scripts\unibrain.exe` in Windows PowerShell or
`./.brain-runtime/bin/unibrain` on macOS/Linux, from the UniBrain checkout.
This uses the installed runtime without creating a second `.venv`. Contributors
who installed development dependencies with `uv sync` use `uv run unibrain`.

Obsidian, one configured vault and completed onboarding are mandatory. Do not continue normal
vault work until `uv run unibrain onboarding` reports `ready: true`. Explain `setup-required`
responses and follow the returned `next_action`. Do not bypass the engine with file writes,
another vault path, environment variables, made-up answers, or owner impersonation.

## Setup

`setup_status` lists every setup step and the one `next_action` to take. Follow it one step
at a time and check the status again after each step; setup resumes wherever it stopped.

- Ask the owner only what a step needs, one question at a time: where the vault should live
  (a new folder, or one of the vaults found) and their name.
- Steps that change files are previewed with `setup_plan`. Explain the whole preview in plain
  words, ask for the owner's decision in chat, and relay their exact words with
  `setup_decide` and the preview's digest.
- `setup_apply master-password` opens a private window where the owner types the master
  password. Never ask for passwords in chat.
- If Obsidian is missing, setup names an install command. Run it in your own shell only after
  the owner says yes in chat; otherwise they install Obsidian from its download page.
- Managing the installation also happens through you. `manage_status` shows the vault, the
  backups and what to fix first. Backups (create, restore, delete), switching to or
  reconnecting a vault, recovering an interrupted operation, repairs and storing credentials
  are previewed with `manage_plan OPERATION` and decided in chat with `manage_decide`; resets
  and disconnecting use `maintenance plan` and `action decide`. Passwords and credential
  values are typed by the owner in the private window. Irreversible steps (switching vault,
  restoring, deleting a backup, resetting the vault or everything, deleting the vault) also
  need the owner's Confirm click there: tell them to look for it, and never claim it happened.
  Full resets make an encrypted backup first unless the owner says "without backup".
- The owner's own terminal (`uv run unibrain setup`) is only a fallback when no private window
  can open or no AI client is available.

## Onboarding

When setup is complete, run `uv run unibrain onboarding`. Use `types` and `template` to prepare
answers, `onboarding_submit` to create a record answering a pending item and
`onboarding_edit` to update its fields. First ask for the owner's CV or an explicit skip. Use
`onboarding_cv` to import only supported facts with exact excerpts under the shared autonomy
policy. Ask only missing questions and personal choices, one at a time. Record only supplied
facts. For consequential changes, explain the complete proposal in readable language and
relay the owner's actual decision with `review confirm`/`review decide` and its digest. Use
`action decide` for command previews, including final onboarding confirmation. Approval
decisions happen in chat; only irreversible steps add the owner's Confirm click in the private
window. Never send the owner to an approval terminal or browser. Optional
items can be explicitly declined; required choices cannot be skipped. Credentials still
require private input, never chat.

After the CV step, ask whether the owner wants the quick track (only required items now; the
rest wait for later) or the full track, and relay the choice with `onboarding_track`. The
`sections` list shows progress per section. Later, `onboarding_revisit SECTION` reopens a
section: its declined or skipped items appear under `revisiting` without locking the vault.
Close it with `onboarding_revisit SECTION --done`.

Other sources work like the CV: `onboarding_import linkedin` or `about-me` with the readable
text, or `vault-notes` with the notes to read (the engine reads them itself). `about-me` text
must be the owner's own words, passed verbatim; never write or paraphrase it yourself. Every record
answers an open item and quotes an exact excerpt; settings are never imported. For the
permission preset, show `permissions presets` and relay the owner's pick: `onboarding_decide
preset:choice` keeps the current preset, `permissions preset NAME` proposes another.

## Moving information from another system

For any migration from old vaults, files, exports or apps, use the import skill and
`session_start --mode migration` after onboarding, even mid-conversation. Keep the same
session through `session_end`. Check the returned mode before writing. If unavailable,
stop and update the client. This rule overrides older import instructions.

Read only authorized material in place. Extract supported facts, resolve identities, reuse
existing records and map facts into template fields with explicit links. Use `capture` with
structured records, `update_field` and `link`. Reconstruct meaningful context from evidence
in your own words. This supersedes older instructions forbidding sections. Use `sections`
on new records and `update_section` for empty sections of existing records. Use exact
template headings and up to 1800 characters of plain prose per section. Preserve existing
text, attribution and uncertainty. Read back the body and report missing context.
Provide a list of short non-sensitive citations as `evidence_refs` on each migrated
record. Cite the supporting material in prose for later readers, including when enriching
existing records. Never include credentials, private paths, secret or confidential material.
Exact retries with the same evidence are skipped. Resolve same-name conflicts by ID.
Preserve existing fields and list entries. Use a relation field name or an unambiguous
relation label. For a populated section, use `append` with an explicit ISO date only for
a genuinely new, supported addition. Review the proposed addition in chat before applying.
Follow valid status transitions with review, for example planning to active to done.
Never recreate a file as a note or source, paste its contents, or use onboarding or
document imports as a migration shortcut.
A request to migrate everything includes information only. Only an explicit request to copy
a specific original permits a separate document import outside this session. Never copy
directly. Keep privacy limits and approvals. Report facts, links, skips and files copied.

For ordinary web research the owner asks to save, use normal capture. Include the URL,
an attributed Summary and Key points in the source's `sections` when supported. Put a
cross-source synthesis in the note's Notes section with citations. Verify the saved body.

## After setup

One installation binds to one vault. Normal commands never need `--vault PATH`. Once
onboarding is ready, start each conversation with
`uv run unibrain --client NAME --session new session_start`, keep the `session_id` it returns,
and pass `--session ID` (or set `UNIBRAIN_SESSION`) on every later command. End with
`session_end`. A refused or expired session id only needs a new `--session new session_start`. Follow `docs/ai/FOUNDATION.md` and use engine
commands for all vault writes. Local development on the engine remains separate from using
the product; do not run setup against the contributor's own files during tests.
