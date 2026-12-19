# AI clients

UniBrain works with any AI client that can run commands on your computer. Setup's
`client-connect` step (decided in chat) prepares the UniBrain folder for them:

| Client | What it gets |
|---|---|
| OpenCode | `AGENTS.md`, skills in `.agents/skills`, slash commands `/unibrain-start`, `/unibrain-status`, `/unibrain-end` |
| Claude Code | `CLAUDE.md`, skills in `.claude/skills`, the same three commands; in the vault, session hooks that start and end a UniBrain session by themselves |
| Gemini CLI | `GEMINI.md`, commands `/unibrain:start`, `/unibrain:status`, `/unibrain:end` |
| Codex and others | `AGENTS.md` and the skills folder |

## Sessions

After using the installer, replace `uv run unibrain` in examples with
`.\.brain-runtime\Scripts\unibrain.exe` in Windows PowerShell or
`./.brain-runtime/bin/unibrain` on macOS/Linux, from the UniBrain checkout.
This uses the installed runtime without creating a second `.venv`. Contributors
who installed development dependencies with `uv sync` use `uv run unibrain`.

A conversation keeps one UniBrain session across separate commands:

```sh
uv run unibrain --client opencode --session new session_start
uv run unibrain --client opencode --session ID find "pricing"
uv run unibrain --client opencode --session ID session_end
```

`UNIBRAIN_SESSION` can hold the ID instead of `--session`. The start commands and Claude Code's
hooks do this for you. A session stores only what is safe for an AI to hold; it never stores
passwords, unlocked access or who the owner is.

In Codex and other shell clients without generated start commands or automatic hooks, the
assistant runs the first command with its own client name and retains the returned
`session_id`. Replace `ID` with that ID and use the same client name on subsequent commands.
Start a new session if it expires; end it when the conversation finishes.

## Chat apps without a shell

Apps that cannot run commands (such as Claude Desktop) can use UniBrain's MCP server. It is
kept for them, separate from the rest of the engine; `clients propose NAME` prepares its entry
for your decision in chat.
