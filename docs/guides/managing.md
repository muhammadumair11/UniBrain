# Managing your installation

Manage your installation through your AI client. Ask in plain words
("back up my vault", "reset the vault", "I moved my vault folder"); the AI plans the step,
shows you a preview and waits for your decision in chat.

## Where things stand

`manage_status` shows the connected vault, your backups, and the one thing to fix first:

| What it says | What the AI does next |
|---|---|
| An operation was interrupted | `manage_plan recover`: puts back what the interrupted step changed. |
| No vault is connected | Setup (`setup_status`), or switching to a vault you already have. |
| The vault is missing | `vault-move` if you moved it, `backup-restore` to restore it, or a new vault. |
| Onboarding decisions are damaged | `repair-decisions` (your answers stay; finished choices are asked again). |
| Installation settings are damaged | `repair-settings` (a copy of the damaged file is kept), then reconnect the vault. |

## Owner operations

Each is previewed with `manage_plan OPERATION` and decided in chat with `manage_decide`.

| Operation | What happens | Your private steps |
|---|---|---|
| `backup-create` | An encrypted, verified backup next to the vault (or where you choose). | Choose a backup password. |
| `backup-restore` | Restores a backup into a new, empty folder; your current vault is untouched. | Click Confirm, then the backup's password. |
| `backup-delete` | Deletes a backup this installation made. | Click Confirm. |
| `vault-move` | Switches to another vault, such as a restored one or one you moved. The preview shows that vault's own permission level and grants. | Click Confirm, then that vault's master password. |
| `recover` | Puts back an interrupted operation's files; later edits stop it rather than being overwritten. | None. |
| `repair-settings`, `repair-decisions` | Repairs damaged files (only when they are damaged). | None. |
| `credential-add`, `credential-rotate` | Stores or replaces a credential for a `secret` record. | The master password, then the value. |

## Resets and removal

Resets use `maintenance plan` and are decided with `action decide`:

- **Cache, settings, onboarding and content resets** need your decision in chat. Content reset
  removes ordinary content and local change history while retaining protected profile, seat,
  role, secret and AI-boundary records, configuration and external backups. It can reopen
  onboarding items whose supporting records were removed. Inspect the exact file preview;
  content reset is destructive even though it needs no extra Confirm click.
- **Full resets and deleting the vault** (`vault`, `everything`, `delete`) also need your
  Confirm click. UniBrain first makes an encrypted backup next to the vault (you choose its
  password) unless you say "without backup".
- **Disconnect** removes UniBrain's connections (client entries, guides, skills, commands and
  Claude Code hooks) and keeps your notes.

## Without an AI client

After using the installer, replace `uv run unibrain` in examples with
`.\.brain-runtime\Scripts\unibrain.exe` in Windows PowerShell or
`./.brain-runtime/bin/unibrain` on macOS/Linux, from the UniBrain checkout.
This uses the installed runtime without creating a second `.venv`. Contributors
who installed development dependencies with `uv sync` use `uv run unibrain`.

The owner's own terminal remains a fallback: `uv run unibrain setup` (setup, moving, repairs)
and the local maintenance commands. It is also what you use on a computer with no screen, where
the private window cannot open.

## Older notes

Ask your assistant to check for older notes. The `check` command counts current,
upgradeable, blocked and encrypted records. A missing version means version 1.
Compatible older notes can be read immediately. The next actual edit saves the
new version with the edit, and undo restores both. Reading never rewrites the note.

To upgrade without editing content, ask for a preview with `migrate versions person`.
The assistant can use `migrate versions person --propose` to prepare up to 25 changes
for one chat decision. Review the paths and target version before approving. Repeat
after approval if more remain. Each approved batch has one history entry.
Confidential, secret, encrypted and purpose-limited records stay out of batches.

For a field conversion, preview with `migrate versions person --convert`. Replace
`person` with the affected type. The installed type definition provides the steps.
Read the listed changes and blocked reasons, then use `--convert --propose` to create
a proposal. Show the complete review before asking for the owner's decision.
Renames, defaults for missing fields and mapped values can be reviewed this way.
A populated field cannot be dropped. Resolve collisions and protected fields separately.
A change in someone's beliefs or circumstances belongs in a dated record.

If a transaction was interrupted, ask for `document recover`. This shared recovery
command covers migrations, undo and native documents. Confirm the preview in chat.
If recovery reports a later edit, preserve it and review the conflict. For records from
a newer installation, update the type definitions first. Never force a version number.

### Reviewing older records

The migration preview reports the eligible total, batch size, remaining eligible
records and blocked count separately. Restricted records stay out of the preview.
If a review exceeds the response budget, the summary and proposal ID can still be
shown. Retrieve the complete review before deciding. A recovery warning means
the last transaction must be settled before another approval. Recovery uses the
history receipt to reconcile the proposal and stops on conflicting file edits.
