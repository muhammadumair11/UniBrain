# UniBrain management

Run `uv run unibrain manage` in your own terminal. The application runs locally in
the terminal; Windows Terminal is recommended on Windows. You can use the mouse,
Tab and Enter to select actions, Escape to cancel a prompt, F5 to refresh status,
`/` to find an action across all sections, Ctrl+L to clear the visible output,
Ctrl+O to hide or show output and give the action workspace more room,
F6 to expand the output panel and restore the workspace,
and Ctrl+Q to exit. Password fields are masked and never copied into the activity log.

The workspace uses a navigation sidebar, installation summary and an action grid with
short descriptions. A tall panel on the right switches between **Output**, **Session**
and **Details**. Logs scroll independently from the controls. On narrower terminals,
the output panel stacks below the controls; F6 makes it use the full workspace height.
Small windows use one action column, and very narrow windows replace the sidebar
with a section selector. The status banner, completion lines and session table use
green **SUCCESS**, red **FAILED**, blue **RUNNING**, and amber **WARNING**,
**CANCELLED** or **PENDING REVIEW** labels. Pending proposals are not shown as applied.
The labels remain meaningful when terminal colors are disabled. Removal previews have separate
**Will remove**, **Will replace** and **Will keep** tabs with scrollable file tables.

Management opens on **Setup**, the first navigation section, with **Start or resume
setup** as its first action. The setup scripts install dependencies and open management. Select
**Setup → Start or resume setup**. Direct `uv run unibrain setup` remains supported.
If the scripts receive a vault path or setup options, they run direct setup instead.

When setup hands off to your AI assistant, it opens a selectable prompt screen.
Use **Copy prompt** (or Ctrl+C) to copy the entire prompt, then paste it into your AI
chat. **Select all** and Ctrl+A select the read-only text. Windows uses its native
clipboard; other supported systems use an available local clipboard tool. If native
copy is unavailable, the screen requests terminal clipboard support and explains the
manual selection fallback without claiming that copying was verified. Close the
screen with Escape. Reopen it anytime from **Setup → AI onboarding prompt**.

## Screens

| Screen | Actions |
|---|---|
| Home | Installation status, open Obsidian, open Atlas, diagnostics |
| Setup | New or resumed setup, AI handoff prompt, onboarding progress, finish onboarding, AI client configuration |
| Vault | Locate a moved vault, switch vaults, disconnect, delete the vault folder |
| Permissions | Inspect pending chat decisions, current permissions and approval rules |
| Backups | Create verified encrypted backups, list registered backups, restore to a new folder, delete a chosen backup |
| Settings | Guided preference changes queued for review, inspect permissions and dial; advanced forms generated from engine command schemas |
| Maintenance | Archive/delete/forget records, reset scopes, recovery, health checks, search rebuild and history |

The management app uses the existing engine and owner workflows. It does not implement
another permission system. AI-only actions and protected changes keep their existing
rules. AI tools cannot launch management or invoke local reset/setup/removal actions.
The CLI and MCP interfaces remain available for automation and AI work.

The AI assistant still interprets your CV and asks personal onboarding questions.
Management displays the handoff prompt and progress; it does not invent answers or
provide its own language model. Protected proposals continue through the browser
approval center. Finishing onboarding is also available as an explicit owner action.

## Reset and removal commands

Use `uv run unibrain reset` for a guided menu. Direct commands support `--dry-run`
to return a structured preview without changing files. Use the global `--json` option
before the command for a structured final response. Interactive execution still asks
for backup choices and confirmation.

| Command after `uv run unibrain` | Effect |
|---|---|
| `reset content` | Clear content in the standard field folders and attachments, derived indexes, proposals and local historical copies; preserve profile/seat folders, onboarding answers, configuration and secrets |
| `reset vault` | Restore the clean shipped template at the same location; remove personal files, configuration, onboarding answers, secrets and local history |
| `reset settings` | Remove the supported permission/preference configuration and pending runtime work; reopen configuration/onboarding review; keep personal records and credentials |
| `reset onboarding` | Reopen onboarding decisions and CV intake; retain existing notes and settings for review |
| `reset cache` | Clear rebuildable search/meaning data; retain notes, settings, credentials and history |
| `reset everything` | Delete the configured vault, remove the binding and identifiable generated integrations for this installation; retain software, external backups and their separate index |
| `disconnect` | Remove this installation's binding and identifiable generated integrations; preserve the vault and notes |
| `vault delete` | Delete the configured vault folder and remove its binding; external client configuration is retained |
| `vault locate PATH` | Reconnect an existing moved UniBrain vault |
| `vault switch PATH` | Explicitly connect/create/adopt another vault; keep the previous vault |
| `vault open` | Open the configured vault in Obsidian |
| `settings edit` | Choose a preference group and its options, then queue the exact changes for owner review |
| `archive RECORD` | Set a supported record's status to archived through the normal engine editor |
| `delete RECORD` | Delete an exact selected record and invalidate derived search data; historical copies remain |
| `forget record RECORD` | Delete an exact selected record, matching change-log entries, shadow copies, pending proposals and local Git history; preserve other current notes and attachments |
| `recover` | Restore the pre-operation files from an interrupted management operation |

`forget review` remains the existing tool for finding fading notes; it does not delete
them. `forget record` is deliberately explicit. Purging a matching change-log entry
also loses undo for other records in that same change. Clearing local Git history
affects the whole vault's local Git history. Both consequences appear in the preview.
Neither command searches for and erases paraphrases or manually copied text in other notes.

The exact file preview is authoritative. Content reset targets the standard content
folders; custom folders outside them are preserved. Profile/seat records, credential
metadata and AI-boundary notes are preserved even inside those folders. Onboarding
can reopen if cleared optional records were its only supporting answers.
Resetting the vault or everything
includes every file inside the vault, including ordinary Obsidian notes adopted earlier.
Close Obsidian and other clients before destructive maintenance. If files change after
the preview, execution refuses the stale plan. Linked vaults and linked files are refused.
The conflict check names the affected file. Approval-service heartbeat and other
temporary runtime updates do not invalidate the preview; the service stops before
its current temporary files are cleared. Full vault resets also clear Obsidian's
saved window layout, so automatic layout updates do not block that reset. Notes,
proposals, permissions and Obsidian plugin configuration still require fresh review
if they change.

Destructive operations record an external recovery journal and original file copies
before applying changes. While an unfinished journal exists, normal engine work is
blocked. Use **Recover interrupted operation** or `unibrain recover` before continuing.
Recovery refuses to overwrite files edited after interruption. Successful operations
remove the temporary recovery copies; keep a separate encrypted backup for later restoration.

Management does not uninstall Obsidian, Python, uv or delete the source checkout.
It does not delete cloud backups, AI conversations, other installations, synced copies,
unregistered exports or external configuration backups created by older client setup.
It does not promise forensic erasure of deleted files. Edited client entries are preserved
by refusing automatic cleanup until the owner resolves them; unrelated entries are retained.

## Backups and services

Approvals use automatic work and decisions in chat. The management app remains
an optional way to inspect state, manage backups and enter credentials privately;
it is not a required approval interface. Use `maintenance plan` and `action decide`
for exact resets from your connected assistant. See [Approvals](APPROVALS.md).

`backup create [DESTINATION]` creates and verifies an encrypted backup outside the vault.
`backup list` lists backups registered by this installation, including missing files.
It does not scan disks for unknown copies. `backup restore ARCHIVE NEW_FOLDER` restores
without switching the active vault; use `vault locate NEW_FOLDER` afterward.
`backup delete ARCHIVE` only accepts a registered backup and requires its filename as
confirmation. Old approval-service markers are used only to stop an already-running
legacy helper during maintenance; no new browser approval service is started.


## Command development

Engine handlers declare metadata once, next to their implementation:

```python
@command("example", "Explain this operation.", "example Garden")
def example(session: Session, ref: str, *, limit: int = 10) -> Envelope:
    ...
```

The shared catalog feeds Typer's CLI adapter, MCP schemas and advanced management
forms. Access checks stay in the dispatcher. Local-only declarations live separately
and are never included in MCP's tool list. The adapter preserves existing command
names, nested groups, JSON inputs, file/stdin inputs and repeated list options.

The registry is small; operation implementations remain explicit code. Textual supplies
widgets, layouts, navigation and worker handling; Typer supplies CLI parsing and help.
