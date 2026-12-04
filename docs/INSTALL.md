# Installation

Obsidian is mandatory. Install the app from <https://obsidian.md/download> on the machine
that hosts your vault. Git is required to clone the repository and for Git-backed history.
Uni-Brain uses the AI already provided by your client; no model API key is needed.

1. Clone the repository from its project page into a folder you can keep, then change into it.
   Replace `<repository-url>` with the address shown on that page:

   ```sh
   git clone <repository-url> Uni-Brain
   cd Uni-Brain
   ```

2. Run `setup.cmd` on Windows or `./setup.command` on macOS. The scripts use uv
   to provision Python and dependencies. The initial setup needs access to the
   installer and package downloads.
3. Setup verifies Obsidian. Choose the full vault folder path, enter your name, and set a
   master password privately in your own terminal. Choose a folder outside the source
   checkout. A new folder, an empty folder, or an existing Obsidian vault is supported.
   Setup adds UniBrain files to an existing Obsidian vault while preserving its notes and
   settings. Conflicting UniBrain filenames stop setup without overwriting anything;
   nonempty unrelated folders are never overwritten.
4. In Obsidian, choose **Open folder as vault**, select the new folder, and open Home.
   Use the built-in Bases and Templates plugins.
5. Answer **Y** in the setup terminal when asked whether the vault is open. If you answer
   **N** or close setup, rerun the setup script to resume at that question. Once confirmed,
   setup displays a prompt to copy into your AI coding app, with the project folder to open.
   Continue onboarding there.
   It calls `uv run unibrain onboarding` and guides every unfinished item automatically.
   Normal operations and Atlas remain locked throughout onboarding.
6. Resolve each item with your own answers, or an explicit decline/not-applicable decision
   where allowed. Required configuration cannot be skipped. Review protected proposals
   in Obsidian or your own terminal. Never share passwords with your AI client.
7. Once all items and approvals are resolved, run `uv run unibrain onboarding_finish` in
   your own terminal. `uv run unibrain onboarding` then reports `ready: true`.

## One installation, one vault

The vault binding is stored in the operating system's local configuration directory,
separately for each installation. Personal settings never enter the source repository.
All clients using that installation resolve the same vault. Normal commands do not
need `--vault PATH` or `UNIBRAIN_VAULT`. Old explicit paths are accepted only when they
match the saved binding; they cannot select another vault or bypass setup.

To resume setup, run `uv run unibrain setup`. To adopt or move to a different initialized
vault, run `uv run unibrain setup NEW_PATH --rebind` and confirm the change locally.
Missing vaults never cause automatic fallback to another location. Resetting or losing
required onboarding state locks normal operations again. Damaged installation settings
can be backed up and repaired through `setup --rebind` in your own terminal.
The same command can repair unreadable onboarding decisions after an explicit local
confirmation. The previous contents are retained in engine history; existing answer
records remain intact and setup confirmations must be completed again. Other damaged
vault configuration should be diagnosed with `unibrain doctor` and corrected locally.

On Windows, setup also checks running Obsidian processes, registered installation and
application paths, the Obsidian protocol, and Start menu/Desktop shortcuts. It remembers
the detected executable outside the repository. If automatic detection fails, setup asks
for the installed executable's path directly; no separate command is required. A downloaded
installer alone is not an installed app.

For an explicit portable/nonstandard Obsidian location, use
`uv run unibrain setup --obsidian /full/path/to/Obsidian.exe` (or the installed platform
executable). Detection confirms a local app installation, not just a vault folder.
If the AI runs remotely, run setup on the vault's own machine; a chat claim alone
cannot satisfy installation verification.

Setup generates ignored local client discovery instructions and skill copies for clients
that support them, preserving existing instructions. Generic Copilot startup guidance is
included in the project. Existing clients may need to reload project instructions/skills.
Clients that ignore project instructions still receive engine blocking responses.

## Clients without local command access

Clients with shell access can use Uni-Brain directly. No separate connection step is required.
For a client that needs MCP, run `unibrain setup_ai --preview` to inspect proposed settings
for detected apps, then `unibrain setup_ai` to approve changes interactively.
Approved changes preserve an existing config in a separate backup file. If OpenCode
reports a manual review, check the effective outbound tool permissions in that client.
Other clients can use the displayed stdio executable and arguments.

## Local meaning search

`context`, `similar` and `help_candidates` report the active `meaning_backend`.
`hashing-v2` indicates word and spelling matching. A `fastembed:` value names the
local embedding model actually loaded. In a source checkout, install the optional
dependency with `uv sync --extra meaning`. When it is installed, new vaults default to
`sentence-transformers/all-MiniLM-L6-v2`, selected for English-only use after meeting the
retrieval targets. Without FastEmbed, Uni-Brain uses the built-in hashing fallback. You can try a
different model for a terminal session by setting `UNIBRAIN_EMBEDDING_MODEL` before running Uni-Brain.
Existing vaults keep their pinned model until the owner changes `_brain/meaning.yaml`.

## Local checks

After onboarding, open the live, read-only Atlas with `unibrain dashboard open`.
Use **Refresh vault** after making changes in Obsidian or through a connected agent.
Use **Read source note** and **Recorded history** in the inspector to look up a record.
A fresh Atlas shows an empty state until the vault has visible records. The Guide and
Getting started panels are available from the live dashboard. Close the launcher with Ctrl+C.

To organize CVs and similar work, put the file in the vault and use
`unibrain template document` or ask your connected agent to register it as a document.
Give each version its own record, with its edition and a `file` link to the attachment.
Link earlier versions via `previous`, and use `opportunity` and `evidence` to record the
reason and sources for the document. Use Documents in the atlas to filter by status,
inspect a version, and open or download the linked file. Browser previews are available
for PDF, text, PNG, JPEG and WebP. Word files download.

Run `unibrain check` after setup. Use `unibrain reset --dry-run`
to preview a reset. Keep an encrypted backup outside the vault if you might need
the old contents. `unibrain restore_backup ARCHIVE NEW_PATH` restores a backup to a new
folder. It does not change the binding; adopt the restored folder with `setup NEW_PATH --rebind`.

## Upgrade from Brain

Run `uv sync --locked` from the updated source, then `uv run unibrain setup EXISTING_PATH`
to bind your existing vault. Complete required onboarding before normal use.
The engine reads the same `_brain/` layout, records, index and history. The old `brain`
command and `BRAIN_` runtime settings still work. When both spellings of a setting are set,
`UNIBRAIN_` takes precedence.

Run `uv run unibrain skills sync` from your terminal to refresh the client skills.
In chat, use `--unibrain` or `--unibrain mirror`. Previously installed skill packs using
`brain.yaml` still validate. New skill packs use `unibrain.yaml`.

Existing client registrations keep their keys so client permissions and references continue
to work. Fresh registrations use a `unibrain_` key. Run `setup_ai --preview` to inspect
settings before applying them. To refresh engine-generated agent instructions, use
`unibrain generate instructions`. Owner-authored instructions are protected.

## Browser approval center

Owner setup starts the approval service in the background. For an existing installation,
run `uv run unibrain approval_service --background` once in your own terminal. The assistant
can then request the page when needed, including from a sandboxed client through the local
service mailbox. No repeated command copying is required for individual approvals.

Unlock the page privately with your vault master password; never send it in chat. Review
complete changes, approve independent groups, reject or request revisions. The same page
provides permission settings, bounded grants, task receipts, optional onboarding choices and
final onboarding confirmation. Required setup choices cannot be skipped. Private sessions
expire after 15 minutes; the page also has a service stop control.

Chat consent starts disabled. Enable narrow scopes in this owner-authenticated interface
if desired. Existing pending proposals keep their original channel; the owner can explicitly
prepare eligible exact changes for fresh chat review. Authority changes always need local
owner review. Protected actions retain their stronger requirements.

## Reviewing AI configuration proposals

Ask the assistant to collect your choices and call `configuration propose`. Supported groups
are dial, privacy, self (reflection features), delegation, and history.allow_ai_commit.
`configuration options` describes valid values and their effects. Constitution and role
changes use the typed record tools. These requests create proposals and do not activate settings.

Every proposal has a versioned table: setting, current, available options, proposed selection,
and effect. The engine generates this table for assistants, Obsidian proposal notes, and the
local review window. Finite choices are validated; free-form content has no fixed menu.
Review all rows: approving a batch applies every row together. A changed target makes it stale.

Run `uv run unibrain review_window` in your own terminal to review pending proposals with
Approve and Reject buttons. You can also use `review approve ID` / `review reject ID`, or mark
proposal decisions in Obsidian and run `sync`. AI cannot impersonate local owner decisions. Explicit chat consent can apply only an already
owner-enabled eligible scope. Approval of dial,
privacy and complete reflection choices also confirms those onboarding items. Optional declines
and final onboarding confirmation still belong to you, through the browser or local terminal.

`clients propose CLIENT` prepares a detected client's UniBrain MCP connection for the same review
flow. It retains only the connection addition and a freshness hash, preserves other client
settings and refuses changed configurations. Other `setup_ai` work retains its existing local
confirmation flow. Vault rebinding, passwords and credential values remain direct owner actions.

AI can request an exact undo of visible ordinary note edits; protected internals and restricted
content require local owner undo. Explicit AI history commits require an approved
`history.allow_ai_commit: true` setting; initialization is still owner-only. Automatic
`session_end` history batching keeps its existing behavior.

## Start onboarding with a CV

The first AI interview question asks for your CV, which you can attach or paste as text.
You may explicitly skip it. The assistant extracts only supported facts, prepares one proposal
with exact CV excerpts, and shows the standard review table. Approve the extracted records
through local review, then answer only the remaining questions one at a time. Settings and
personal choices still need your answers. The original CV file and full text are not copied
into the vault automatically; selected facts, supporting excerpts and a source record are kept.

## Completely reset a test vault

Close Obsidian and stop any dashboard/review servers using this vault. From the source checkout,
preview the bound vault and affected files with `uv run unibrain reset --dry-run`. To erase its
contents and restore the current clean template, run `uv run unibrain reset` in your own terminal.
The command offers an encrypted backup outside the vault (default yes), then requires you to
type the vault folder's name. It checks that files have not changed since preview.
After completion, it shows a plain-language confirmation, backup status and the next setup
command. Use `uv run unibrain --json reset` for a structured completion response;
`--dry-run` keeps its structured preview.

A full reset removes notes, attachments, CV intake, settings choices, secrets and master-key
configuration, review proposals, indexes and history stored inside that vault. It restores the
shipped starter files; this is a clean usable template, not a literally empty folder. Existing
external backups, AI app chat history, external client configuration and the installation's
binding to the same folder remain. Reset accepts valid older version-1 vault manifests and
restores the current template, so an engine update does not prevent testing from scratch.

After reset, run `uv run unibrain setup` locally. Enter an owner name and a new master password
privately, reopen the vault in Obsidian and confirm it. Then ask your AI to continue onboarding;
it starts by asking for your CV. No reset is performed by asking the assistant for instructions.
