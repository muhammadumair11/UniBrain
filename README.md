# Uni-Brain

**One shared memory. Many ways of thinking.** Uni-Brain turns an Obsidian vault into a map of your
life — people, conversations, ideas, decisions, what you intend and what you actually do — and
lets the AI assistant you already use (Claude Code, OpenCode, Codex, Claude Desktop) work on it
safely. You talk; the assistant picks the right skill, saves what matters, links it to what you
already know, asks "who is this?" about new names, challenges your plans with your own records,
and tells you, with evidence, who you are becoming next to who you said you want to be.

## The idea

- **You are the witness, not the thoughts.** Uni-Brain separates *you* — your values and who you
  want to be (the seat) — from everything that passes through: feelings and thoughts that arise,
  intents, actions, events and reflections. No AI may change the seat; it can only propose.
- **The loop.** The AI says who you are by what you do (portraits, each with at least three
  dated records as evidence). You say who you want to be (aspirations). The `gap` report shows
  the distance; the critic and the weekly review argue from it; you reply.
- **A web of ideas.** Notes are split into ideas and linked by explicit relations and by
  meaning, so a question about "a message queue" finds your notes on Kafka.
- **The engine never thinks.** Uni-Brain's engine is deterministic: it validates, links, searches,
  logs every change with undo, and enforces who may change what. All the thinking happens in
  your AI client, through skills written in plain language.

## Quick start

**Obsidian is required. Uni-Brain's normal operations stay locked until setup and onboarding
are complete.** Install the Obsidian app, then configure one vault for this installation.
AI assistants should begin with [the startup instructions](docs/ai/START.md).

Keep your vault outside the source checkout so your personal notes never enter a code commit.
On Windows, run `setup.cmd`. On macOS or Linux, run `./setup.command`. The setup script installs
the required dependencies, verifies Obsidian, and creates or adopts a vault in your chosen
location. Open that folder in Obsidian, then let your existing AI client guide onboarding.
No model API key or separate AI provider is required.

To set it up manually:

```sh
uv sync --extra meaning
uv run unibrain setup
uv run unibrain onboarding
# After the owner completes all setup items and required approvals:
uv run unibrain onboarding_finish
uv run unibrain dashboard open
```

Once setup reports ready, just talk in your AI client: "Had coffee with Ali, he's
moving to Berlin and works on Kafka." Use `--unibrain` to call the router explicitly in chat. It says which skill it is running,
saves the conversation, its ideas and Ali's new facts as one change you can undo, and asks
about anyone it does not know.

Atlas starts with the records in your own vault. Open **Guide** or **Getting started**
from the dashboard to learn how to use it.

The vault location is remembered outside the repository. Normal commands do not need a
`--vault` argument. Only an explicit owner action, `unibrain setup NEW_PATH --rebind`,
can change the binding. Interrupted onboarding resumes at the unfinished steps.

## Safety by design

- Every write goes through the engine, which validates it and records it with undo.
- Your values and aspirations, deletes and statements about you wait for your approval.
- Owner-only commands need your own terminal, so an assistant with a shell cannot approve
  its own proposals.
- Emails and chats are read live and never stored unless you ask; nothing is sent to
  anyone without your approval of the exact text.
- The engine never calls a generative AI; an optional local embedding model is the only model
  it runs.

## Guides

- [Installation and setup](docs/INSTALL.md)
- [Using Uni-Brain](docs/simple/README.md)
- [Instructions for connected AI clients](docs/ai/FOUNDATION.md)
- [Local tracing](docs/tracing.md)
- [Contributing](CONTRIBUTING.md)
- [Documentation license](docs/LICENSE.md)

Licensed under Apache-2.0. The optional embedding model
`sentence-transformers/all-MiniLM-L6-v2` is Apache-2.0 licensed.
