# Getting started

UniBrain is set up and run through the AI client you already use (OpenCode, Claude Code, Codex,
Gemini CLI or another client that can run commands on your computer). You talk to it in chat;
it runs `unibrain` commands for you. You never need a terminal app of UniBrain's own.

## What you do yourself

- **Decide in chat when required.** Routine saves can apply automatically within your request
  and permissions. Setup changes and other actions requiring approval return a preview in
  plain words. Your answer in chat is the decision.
- **Type passwords in the private window.** When a password is needed, a small UniBrain window
  opens on your screen. Type it there, never in chat. The AI only learns whether it worked.
- **Click Confirm for irreversible steps.** Deleting the vault, a full reset, restoring a backup,
  deleting a backup or switching to another vault also need your click in that private window.
  The AI cannot click it for you.

## Steps

1. **Install Obsidian** from [obsidian.md](https://obsidian.md/download), or let the AI install
   it: UniBrain names the install command for your computer and the AI runs it after your yes.
2. **Get the UniBrain folder** onto your computer (clone or download this repository) and open
   that folder in your AI client.
3. **Say "Set up UniBrain by following docs/ai/START.md".** Name the file: on a fresh copy the
   client's own instruction files (`AGENTS.md`, `CLAUDE.md`) do not exist yet. The AI follows
   [the start guide](../ai/START.md):
   - If `uv` or the dependencies are missing, it asks to run the installer
     (`./setup.command` on macOS and Linux, `setup.cmd` on Windows) and runs it after your yes.
   - It runs `uv run unibrain setup_status`, which lists every setup step and the next one.
   - It asks where your vault should live (a new folder, or an Obsidian vault you already
     have) and your name, then shows a preview of the vault it will create. You decide in chat.
   - The private window asks you for a **master password**. Keep it safe: it cannot be
     recovered.
   - It opens the vault in Obsidian and connects your AI client (guides, skills and slash
     commands; optional rules that keep the AI from editing vault files directly).
4. **Onboarding.** The AI asks for your CV first (or you skip it), then only for what is still
   missing, one question at a time. You can choose:
   - the **quick track**: only the required items now, the rest later;
   - the **full track**: everything now.
   You can also bring facts in from a LinkedIn export, your own "about me" text or notes already
   in your vault. Each fact quotes the exact text it came from. Your values, privacy and
   permissions are always your own choices, never taken from a document.
5. **Ready.** When onboarding finishes, everyday use is unlocked. Any section can be reopened
   later (`onboarding_revisit`) without locking anything.

## Everyday use

After using the installer, replace `uv run unibrain` in examples with
`.\.brain-runtime\Scripts\unibrain.exe` in Windows PowerShell or
`./.brain-runtime/bin/unibrain` on macOS/Linux, from the UniBrain checkout.
This uses the installed runtime without creating a second `.venv`. Contributors
who installed development dependencies with `uv sync` use `uv run unibrain`.

Each conversation is one UniBrain session. In OpenCode and Gemini CLI, start it with the
`/unibrain-start` (or `/unibrain:start`) command. In Claude Code opened in your vault, once you
accepted the vault rules and trusted the folder, it starts and ends by itself. Then just talk:
"Remember that…", "What do I know about Sara?", "Review my week". See [skills](skills.md) for what you can ask.

In Codex and other shell clients without start commands or hooks, the assistant starts a
UniBrain session, retains its ID for later commands, and ends it when the conversation finishes.
See [AI clients](ai-clients.md#sessions).

## If something goes wrong

Ask the AI "What is the state of my UniBrain?". It runs `manage_status`, which names the one
thing to fix first (an interrupted operation, a moved vault, damaged settings) and the step
that fixes it. See [managing your installation](managing.md).
