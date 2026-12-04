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
