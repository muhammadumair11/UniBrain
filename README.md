# UniBrain

**One shared memory. Many ways of thinking.**

UniBrain gives the AI assistant you already use a connected memory of your knowledge,
projects, relationships, decisions, and intentions. You talk naturally; your assistant
uses UniBrain to organize what you choose to save, find relevant records, and help you
think with them later.

That memory lives in an **Obsidian vault on your computer**. Use it to remember a
conversation, connect something you learned to a project, weigh a decision against your
priorities, or reflect on the distance between your intentions and recorded actions.
Different AI clients can work with the same vault through the same engine.

Keep reusable original PDFs, CVs and templates in the [native document library](docs/guides/document-assets.md):
import once, select an edition, and retrieve its verified file for a later task.

**Early public release · Actively developing**

**Start here:** open this folder in your AI client and say "Set up UniBrain by following
docs/ai/START.md". The
[getting started guide](docs/guides/getting-started.md) walks through it. Obsidian and
completed onboarding are required. UniBrain uses your existing AI client; it needs no separate
generative AI API key.

## Contents

- [Getting started](#getting-started)
- [What using UniBrain looks like](#what-using-unibrain-looks-like)
- [A day with UniBrain](#a-day-with-unibrain)
- [Things you can ask](#things-you-can-ask)
- [How a conversation becomes connected knowledge](#how-a-conversation-becomes-connected-knowledge)
- [How the system works](#how-the-system-works)
- [The philosophy: the witness and the loop](#the-philosophy-the-witness-and-the-loop)
- [Explore your vault with Atlas](#explore-your-vault-with-atlas)
- [Control, privacy, and approvals](#control-privacy-and-approvals)
- [Skills and extensibility](#skills-and-extensibility)
- [Technical overview](#technical-overview)
- [Current scope and practical limits](#current-scope-and-practical-limits)
- [Frequently asked questions](#frequently-asked-questions)
- [Development and further reading](#development-and-further-reading)

## Getting started

Everything happens in **your AI chat**. UniBrain does not include its own chatbot or app; it
gives the AI client you already use (OpenCode, Claude Code, Codex, Gemini CLI or another client
that can run commands on your computer) tools and a shared memory. You do three things yourself:

- **Decide in chat when required.** Routine work can apply automatically within your request
  and permissions. Changes requiring approval return a preview for your decision.
- **Type passwords in the private window.** A small UniBrain window opens when a password is
  needed; never type passwords into chat.
- **Click Confirm for irreversible steps.** Deleting the vault, a full reset, restoring or
  deleting a backup and switching vaults also need your click in that window, which the AI
  cannot give.

### 1. Get ready

| You need | Why |
|---|---|
| [Obsidian](https://obsidian.md/download) | Opens your vault: the folder holding your notes. The AI can install it for you after your yes. |
| This repository on your computer | The UniBrain software. Keep it separate from your vault folder. |
| An AI client that can run local commands | Runs UniBrain on the computer holding your vault. |
| Internet for the first installation | Downloads Python, dependencies and, when used, the local search model. |

From this repository's **Code** menu, copy its clone URL, then:

```sh
git clone <repository-url> UniBrain
```

### 2. Set up in your AI client

Open the `UniBrain` folder in your AI client and say:

```text
Set up UniBrain by following docs/ai/START.md.
```

(Name the file: on a fresh copy, `AGENTS.md` and `CLAUDE.md` do not exist yet; setup writes
them for your client.)

The AI follows [the start guide](docs/ai/START.md): it installs the dependencies after your yes,
checks every setup step with `setup_status`, asks where your vault should live (new, or an
Obsidian vault you already have), shows you the preview, asks for your master password in the
private window, opens the vault in Obsidian and connects itself. Setup resumes wherever it
stopped.

### 3. Onboarding

The AI asks for your CV first (or you skip it), then only for what is still missing, one
question at a time, on a **quick** or **full** track. Facts can also come from a LinkedIn
export, your own "about me" text or notes already in the vault, each quoting the exact text it
came from. Your values, privacy rules and permissions are always your own choices.
**You are ready when onboarding reports `ready: true`.**

### 4. Try your first real task

| Say this in your AI chat | What it does |
|---|---|
| "Save this idea: test the smallest useful version of my project first." | Creates a record from information you supplied. |
| "What have I saved about testing my project? Show the supporting notes." | Retrieves saved information with source references. |
| "Help me compare these two options using my recorded priorities." | Uses your saved context to help you think through a decision. |
| "Give me my daily brief." | What is due, open loops and pending decisions. |

### Coming back, and when something goes wrong

Ask your AI "What is the state of my UniBrain?". It runs `manage_status`, which names the one
thing to fix first: an interrupted operation, a vault that moved, damaged settings. Backups,
restores, resets and moving to another vault are also done through the AI, previewed and
decided in chat; see [managing your installation](docs/guides/managing.md).

## What using UniBrain looks like

The conversations below are **fictional illustrations of intended behavior**, not
recorded product output. Actual wording comes from your AI client. Answers depend on
what you have saved, the evidence available, and the permissions you have chosen.

### Remember a conversation

> **You:** I had coffee with Ali today. He has worked on sensor networks and suggested
> that our prototype should handle duplicate messages. I offered to send him the project brief.
>
> **Assistant:** Which Ali do you mean? I found two people with that name.
>
> **You:** Ali Khan, my former classmate.
>
> **Assistant:** I'll save the conversation, attribute the suggestion to Ali Khan, and
> record your offer to send the brief. I'll link the idea to the prototype if the
> existing project record matches.

You can later ask, “What did Ali suggest?” or “What follow-up did I offer?” The assistant
retrieves the saved records and cites the paths supporting its answer.

### Turn scattered thoughts into something usable

> **You:** I'm collecting ideas for a community garden, but they're scattered across my
> notes. Help me organize what I have and identify a manageable first step.
>
> **Assistant:** I'll find the relevant records, separate the ideas from decisions you've
> already made, and check the constraints you've recorded. Then I'll suggest a first step
> and show which notes support it.

You can think aloud before deciding what to keep. Ask explicitly when you want a plan,
decision, or new commitment saved.

### Make a decision with context

> **You:** Should I add another feature to the prototype or finish testing the current version?
>
> **Assistant:** I'll compare both options with your recorded deadline, priorities, and
> earlier decisions. I'll also challenge the option you currently prefer and point out
> what the records cannot establish.
>
> **You:** Finish testing. Save that decision, including why, and set a review date.

The decision can carry its options, reasons, confidence, expected outcome, and review
date. You have a record to revisit when you learn what happened.

### Reflect without turning an interpretation into a verdict

> **You:** Review my week against my intention to finish what I start.
>
> **Assistant:** I'll compare recorded actions with that aspiration, keeping plans and
> reflections separate from completed work. If the records are sparse, I'll say so.
> What went well, and what would you like to understand about this week?

Any proposed next commitment needs your confirmation. Observations about recurring
behavior need supporting evidence and leave room for your disagreement.

## A day with UniBrain

Here is how those interactions might fit together after onboarding:

| Moment | What you say | How the records become useful |
|---|---|---|
| Morning | “What did I decide about the prototype, and what remains unresolved?” | Retrieve the decision, its reasons, and related open work. |
| After a conversation | “Save what Ali suggested and the follow-up I offered.” | Keep the conversation, attribution, relevant idea, and follow-up connected. |
| While learning | “Here are my lecture notes. Save the key ideas and connect them to the prototype where relevant.” | Keep the lecture as a source and distinguish its ideas from your own takeaways. |
| When stuck | “Who do I know who could help with this specific problem?” | Search recorded relationships and expertise, with evidence for each suggestion. |
| Before committing | “Challenge this plan using my earlier decisions and current constraints.” | Surface relevant tradeoffs, contradictions, and unanswered questions. |
| At a weekly review | “What did I actually record doing, and how does it compare with my priorities?” | Bring actions, intentions, and aspirations into one evidence-based review. |

You do not have to keep all of life in the vault. Its usefulness grows from the records
you deliberately add and the connections you can verify.

## Things you can ask

These are example chat prompts, not commands you need to memorize. Your assistant
selects a skill, asks when something is ambiguous, and uses the engine's tools.

### Everyday life and relationships

| Try saying | Expected behavior |
|---|---|
| “Remember that the community center closes early on Fridays.” | Save the fact with the context you supplied. |
| “Save these meeting notes, keeping everyone's suggestions attributed.” | Capture the conversation and supported ideas; clarify uncertain identities. |
| “What did I last discuss with Sara?” | Answer from available conversation records, with citations. |
| “What follow-up did I promise after that meeting?” | Retrieve recorded commitments; explain any missing evidence. |
| “Who could help me plan a small exhibition?” | Suggest up to three people with relevant recorded experience or connections. |
| “Draft a message asking Ali to review the brief. Show it to me before sending.” | Prepare a draft; sending needs your exact approval and a suitable client tool. |

### Learning and connected knowledge

| Try saying | Expected behavior |
|---|---|
| “Here are my chapter highlights. Keep the author's claims separate from my reactions.” | Save attributed ideas linked to the source. |
| “Save the useful ideas from this lecture transcript.” | Work from the supplied material and retain source details. |
| “What have I already learned about handling duplicate messages?” | Find relevant ideas and read the underlying notes before answering. |
| “How does this new idea connect to my existing project notes?” | Explore explicit links and meaning matches; verify proposed connections. |
| “Quiz me on my notes before showing me what I wrote.” | Support a recall attempt before revealing the saved material. |

### Work, projects, and decisions

| Try saying | Expected behavior |
|---|---|
| “Help me compare these two project ideas against my priorities and available time.” | Compare options against recorded context and stated constraints. |
| “Save this decision, including the alternatives and what would change my mind.” | Create a decision record you can revisit. |
| “Imagine this project failed. What assumptions should I test first?” | Use the premortem workflow to examine plausible failure points. |
| “Compare this fellowship's requirements with the experience I have recorded.” | Assess fit with cited evidence and keep unknowns visible. |
| “Track this application and register the new version of my statement.” | Link an opportunity, its status, supporting records, and the document version. |

### Reflection and maintenance

| Try saying | Expected behavior |
|---|---|
| “I want to become someone who finishes what they start.” | Help express an aspiration; saving it needs your confirmation in chat. |
| “What do my records suggest about how I approach unfinished work?” | Look for dated evidence and counter-evidence before proposing a pattern. |
| “Reflect this journal entry back to me before offering advice.” | Use the optional mirror workflow, when enabled. |
| “Review my week and help me choose one realistic commitment.” | Review the evidence and wait for confirmation before saving a commitment. |
| “Find disconnected ideas, stale information, and possible duplicates.” | Produce a maintenance plan and report within the configured permissions. |
| “Draft a reusable workflow for capturing papers and linking their claims to my project.” | Create an inactive skill draft for validation and your confirmation in chat. |

To request routing explicitly, begin a chat message with `--unibrain`, for example:

```text
--unibrain Save these meeting notes, then remind me what we previously decided.
```

The assistant can propose an ordered chain of skills. That chat prefix is separate from
the `unibrain` terminal command.

## How a conversation becomes connected knowledge

A saved conversation can connect people, ideas, and follow-ups with records already in
your vault. Consider the fictional coffee conversation above:

```mermaid
flowchart TD
    C["Coffee conversation"] -->|participant| P["Ali Khan"]
    C -->|captures suggestion| I["Handle duplicate messages"]
    C -->|captures offer| F["Send the project brief"]
    I -->|relevant to| J["Sensor prototype project"]
    F -->|recipient| P
    F -->|concerns| J
```

These are conceptual relationships, not a literal schema listing. Links are added only
when supported by the material and the applicable record types.

The important details remain available: who said something, which conversation it came
from, whether it was a suggestion or a commitment, and what you actually confirmed.
Uncertain statements remain uncertain. A name match does not silently decide identity.

Later, “Who could help with the prototype?” can lead through a relevant idea to its
conversation and participant. The assistant must still read the supporting record:
a connection explains how a source was found; its contents establish what it supports.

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

## How the system works

There are three main responsibilities: **your AI client reasons, UniBrain manages
records and permissions, and your Obsidian vault holds the files.**

```mermaid
flowchart TD
    U["You"] --> C["Your existing AI client"]
    S["Skills and project instructions"] -->|guide the workflow| C
    C -->|local commands or MCP tools| E["UniBrain engine"]
    E -->|validated reads and writes| V["Your Obsidian vault"]
    E -->|retrieve related records| I["Local search indexes"]
    V -->|rebuildable data| I
    E -->|consequential change preview| R["Your decision in chat"]
    R -->|exact approved change| E
    V -->|browse and edit| O["Obsidian"]
    E -->|read-only views| A["Atlas dashboard"]
```

**Your existing AI client** interprets your request and writes the response. A client
with local command access can operate the engine directly. MCP provides another tool
interface for clients that need it.

**Skills** describe procedures in plain language: how to capture a conversation, answer
from notes, challenge a plan, prepare an application, or conduct a review. The router
recommends an appropriate skill or chain; it asks when the request is ambiguous.

**The engine** validates structured records, enforces its policies, resolves links,
retrieves context, and records supported changes in history. Its rules are deterministic;
the AI client's interpretation and prose can vary.

**The vault** holds Markdown records, attachments, and configuration. Search indexes
are derived data that can be rebuilt. You can inspect the underlying notes in Obsidian.

Switching AI clients does not automatically import every conversation from those apps.
The shared memory is the information saved in the configured vault.

## The philosophy: the witness and the loop

UniBrain treats your values, your experiences, and an AI's interpretation of those
experiences as different things. That distinction shapes both the records and the
permissions around them.

### The witness, the seat, and the field

The **witness** is the person observing their experience and making choices. A thought,
feeling, or repeated behavior can be observed without becoming a final definition of
who that person is.

The **seat** holds your chosen direction: your values, aspirations, and the rules that
govern what an assistant may do. You decide these. An assistant can help express them
and propose changes; consequential changes wait for your confirmation in chat.

The **field** holds what you record and work with: conversations, ideas, thoughts,
feelings, intentions, actions, events, and reflections. AI assistance operates here
within the permissions you have chosen.

| Concept | In ordinary language | Example |
|---|---|---|
| Value | What matters to you | “Learning matters to me.” |
| Aspiration | Who you want to become | “I want to finish what I start.” |
| Intent | What you mean to do | “I intend to test the prototype this week.” |
| Action or event | What a record says happened | “I completed the first test on Thursday.” |
| Arising | A thought or feeling you noticed | “I noticed frustration when the test failed.” |
| Portrait | An interpretation of recurring recorded behavior | A dated, evidence-backed observation you can agree with, contest, or veto. |

### The loop

Reflection connects your chosen direction with your recorded experience, then returns
the decision to you.

```mermaid
flowchart TD
    S["Your chosen values and aspirations"] -->|provide direction| I["Intentions and commitments"]
    I -->|compare with| A["Recorded actions and events"]
    A -->|supply evidence for| R["Review gaps and possible patterns"]
    S -->|provide the reference point| R
    R -->|invite your response| O["Agree, correct, contest, or decline"]
    O -->|choose the next step| I
    O -->|owner may revise| S
```

A weekly review keeps intended actions separate from recorded completions. A proposed
portrait needs at least three of your own supporting records spanning more than one
week, with a review date. The assistant is instructed to consider counter-evidence and
use language about behavior rather than diagnoses or fixed identity.

Missing records remain missing information. The system cannot establish everything you
did, felt, or meant from a partial vault. Reflection features can be enabled or disabled,
and the owner retains the final response to interpretations about them.

## Explore your vault with Atlas

Atlas is the local, read-only dashboard for the records in your vault. After onboarding:

```sh
uv run unibrain dashboard open
```

Use it to explore connected records, inspect activity, browse projects and documents,
read a source note, and inspect recorded history. Health, reflection, maintenance, and
guide views provide other ways to understand the available records.

Document records can connect a file with its version, an earlier edition, an opportunity,
and supporting evidence. Available previews include PDF, text, and common image formats;
Word documents download for opening in a suitable app.

Use **Refresh vault** after changes. Atlas displays the underlying vault data; it does
not supply a separate generative AI. Approve consequential changes in your AI chat.
A standalone Atlas export is a snapshot of the data visible at export time.

### Explore UniBrain City

Choose **Open city** in the live Atlas view or run `uv run unibrain dashboard open --city`.
On Windows you can double-click **Open UniBrain City.cmd** in this checkout.
Keep the launcher open while browsing. Press Ctrl+C there to stop the local server.

City uses the same visibility rules as Atlas. Search by title, path or tag, or use
**Records** to filter by type. Select a building to explore its floors and objects.
Busy districts group several records in one building. Open a record's links to
follow connections, or choose **Read original record** to load the note on demand.
While visible, City checks for saved changes every four seconds. It catches up
when you return to the tab. Select the change notice to visit a new or edited record.
New buildings fill nearby vacant lots. When space runs out, the street grid and
shoreline expand together on the same island. Addresses are stable during live updates. A full
reload replans the city from the current vault. The city is read-only and needs WebGL 2.
The live view bundles its graphics and fonts locally. Standalone exports remain Atlas snapshots.

## Control, privacy, and approvals

UniBrain has two approval modes: **Automatic** and **Ask in chat**. The AI handles routine
work within your request and the permission preset you chose (Careful, Balanced or
Hands-off). For a consequential choice it explains what will change, asks you in the
conversation, and carries out that exact decision. You can approve, reject or ask it to
rethink.

Chat decisions are attested by your AI client, so a few steps add one only you can take:
passwords are typed in the **private window**, and irreversible steps (deleting the vault, a
full reset, restoring or deleting a backup, switching vaults) need your **Confirm click**
there. Full resets make an encrypted backup first unless you say otherwise. During setup you
can also stop AI clients opened in your vault from editing its files directly.

CV and other imports follow the same rules: explicitly supported facts, each with its exact
excerpt, can be saved under your autonomy setting; your values, privacy and permissions are
separate choices. See [approvals and privacy](docs/guides/approvals-and-privacy.md).

## Skills and extensibility

UniBrain ships **60 skills** across capture, recall and people, learning, thinking and deciding,
work and projects, writing, daily flow, reflection, life admin and vault care, for example
`capture`, `ask`, `decide`, `weekly`, `daily-brief`, `meeting-prep`, `research`, `follow-ups`
and `stale-review`. See [the skills guide](docs/guides/skills.md) for the full list.

A skill is a Markdown procedure plus a manifest listing the commands it may use, the record
types it may write, its risk and the **triggers** that route requests to it, so a new skill
needs no engine code. Skills can be chained when a request needs several steps. Your
corrections can become routing preferences, while permissions continue to apply independently.

`skill-maker` drafts new skills from a description, optionally starting from a template.
Drafts are checked (examples, size, routing) and start inactive; installing one is your
decision in chat. A reusable procedure does not by itself create an always-on background
worker or a scheduled job.

## Technical overview

The engine is Python, with one command registry that the `unibrain` CLI (the main interface
for AI clients) and the optional MCP server share. Setup gates and command policies sit in
that path. The local dashboard also checks initialization before returning vault data.

| Component | Responsibility | Source |
|---|---|---|
| Command bus | One command registry, and the middleware every command runs through | [`src/brain/app/`](src/brain/app/) |
| Command line | The `unibrain` CLI generated from the registry | [`src/brain/entrypoints/cli/`](src/brain/entrypoints/cli/) |
| Features | Command handlers, one slice per area (retrieval, records, governance...) | [`src/brain/features/`](src/brain/features/) |
| Interfaces | Optional MCP server, dashboard, the owner's terminal fallback | [`src/brain/interfaces/`](src/brain/interfaces/) |
| Setup and management | Setup steps, AI-client connection, backups, vault moves, recovery, repairs | [`src/brain/onboarding/setup/`](src/brain/onboarding/setup/) |
| Onboarding | Recipe (as data), progress, tracks, imports, the setup gate | [`src/brain/onboarding/`](src/brain/onboarding/) |
| Skills | Manifests, routing from triggers, quality gates, drafts | [`src/brain/skills/`](src/brain/skills/) |
| Records and schema | Typed records, templates, validation, identity and links | [`src/brain/kernel/`](src/brain/kernel/) |
| Retrieval | Indexed search, context walks, purpose and visibility filtering | [`src/brain/index/`](src/brain/index/), [`src/brain/read/`](src/brain/read/) |
| Meaning search | Required local embeddings (FastEmbed), checked by the doctor | [`src/brain/meaning/`](src/brain/meaning/) |
| Writes and history | Capture, edits, proposal review, change logs and undo | [`src/brain/write/`](src/brain/write/), [`src/brain/history/`](src/brain/history/) |
| Rules and sensitive data | Policy, roles, settings, presets, secret storage and disclosure | [`src/brain/agency/`](src/brain/agency/), [`src/brain/secrets/`](src/brain/secrets/) |
| Write-policy rules | One small rule per concern (red lines, roles, delegation, grants...), run in a fixed order | [`src/brain/agency/rules/`](src/brain/agency/rules/) |
| Reflection and maintenance | Evidence-based reports, gaps, reviews, gardening | [`src/brain/self/`](src/brain/self/), [`src/brain/loop/`](src/brain/loop/) |
| Shipped workflows | Skill instructions, metadata, and routing examples | [`template/_brain/skills/`](template/_brain/skills/) |

### Records, relationships, and retrieval

Markdown frontmatter gives a record its type and fields. YAML type definitions specify
validation, sections, relationships, and storage conventions. The shipped types cover
people, organizations, conversations, sources, ideas, projects, tasks, documents,
opportunities, decisions, predictions, values, aspirations, and more. Vaults can define
additional types using the same system.

SQLite indexes provide derived search data. Context retrieval follows explicit
relationships and can use meaning matches to find relevant starting points. Responses
can explain the path used to reach a record. A similarity score is a retrieval signal;
the assistant still has to verify any factual claim against the source.

Local sentence embeddings run through FastEmbed; they are required, not optional, and the
doctor reports the active model. The default model downloads once on first use and then
runs offline on the CPU. The reported `meaning_backend` names the model in use. Current
documented model selection focuses on English.

### Three kinds of information

The record model distinguishes **memory** (facts and events), **model** (interpretations
and beliefs), and **agency** (rules, roles, and authority). The seat designation adds
protection to chosen values and aspirations. This keeps an interpretation, its evidence,
and the authority to act on it separately inspectable.

### Inspecting and operating the project

After onboarding, examples of direct commands include:

After using the installer, replace `uv run unibrain` in examples with
`.\.brain-runtime\Scripts\unibrain.exe` in Windows PowerShell or
`./.brain-runtime/bin/unibrain` on macOS/Linux, from the UniBrain checkout.
This uses the installed runtime without creating a second `.venv`. Contributors
who installed development dependencies with `uv sync` use `uv run unibrain`.

AI clients first start with `uv run unibrain --client NAME --session new session_start`,
retain the returned `session_id`, and pass `--client NAME --session ID` before every later
command. End with `session_end` using the same client and session. The examples below omit
these repeated session options. The owner can also run the commands in a terminal.

When a one-off AI command returns `data.resume_session`, the client should keep that
value private and pass it as `--session ID` with the same `--client NAME` for every
review page and decision. The session ID inside the approval metadata cannot resume
a CLI session. If the handle is lost or expires, prepare a fresh request and review it
again. Never reuse an earlier confirmation.

Read all pages before approving. To decline an unread request, use `review decide`
with `reject` and the exact digest. A repeated group approval returns `already-applied`
and the original receipt, without creating another change.

```sh
uv run unibrain --help
uv run unibrain types
uv run unibrain template decision
uv run unibrain find "prototype"
uv run unibrain check
uv run unibrain dashboard open
```

To inspect permissions or diagnose a problem:

```sh
uv run unibrain permissions show
uv run unibrain permissions presets
uv run unibrain permissions rules
uv run unibrain doctor
```

Confirm consequential actions in chat. Private credential input stays separate from approval. See the
[AI command contract](docs/ai/FOUNDATION.md) for detailed attribution, permissions,
retrieval, and workflow rules.

## Current scope and practical limits

This is an early public release under active development. The source implements the
engine, skills, initialization gate, and local views described here. Individual outcomes
also depend on the client, the quality of saved information, and its available tools.

- **Client compatibility varies.** Instruction and skill discovery differ across apps.
  Opening a project in a client without local command or MCP access does not provide
  access to a vault on another computer.
- **Capture is intentional.** Other AI chat histories, inboxes, and files do not enter
  the vault automatically. Connected apps require the client's own integrations.
- **Source access matters.** A video URL alone may provide too little material; the
  assistant should request a transcript or notes when needed. File creation and editing
  depend on the tools available in the client.
- **Search has limits.** Meaning matching is only as good as the configured embedding
  model, and multilingual retrieval is not established by the documented English model
  choice.
- **Reflection is bounded by evidence.** Missing activity stays unknown. A portrait is
  contestable, and application-fit scores are structured planning aids rather than
  predictions of acceptance or success.
- **Automation needs a runner.** Weekly reviews and gardening can be requested in chat.
  Scheduled execution needs a separately configured client or scheduler to run them.
- **Atlas is read-only.** Ask your assistant to make changes through the engine;
  consequential decisions are confirmed in chat.

## Frequently asked questions

### Do I need another model, API key, or OpenRouter account?

UniBrain uses the intelligence already provided by your AI client. Its engine makes no
generative AI calls. Your client still needs whatever model access its own setup requires;
its subscription or usage costs are separate. Local embedding search is optional.

### Why require Obsidian?

Obsidian is the required app for opening and working with the vault. UniBrain stores
structured Markdown records in that vault and enforces the Obsidian/setup requirements
before normal engine use. You can inspect the files and their links directly.

### Can several AI clients use the same memory?

Yes, when they are configured to operate the same installation and bound vault. That
shares saved records, not every client's hidden context or complete chat history.

### Can I start using it before finishing onboarding?

Normal operations stay blocked. The assistant receives the unfinished setup stage and
next action, and can guide you through permitted setup work. Optional personal questions
can be declined; required configuration and approvals must be completed.

### Can I keep using Obsidian manually?

Yes. The vault is editable in Obsidian. Engine validation, provenance, proposal handling,
and command-level undo apply to supported engine operations; manual edits have their
own consequences. Use the health checks and history tools when reconciling changes.

### Is it fully offline?

Vault storage, indexes, the engine, and Atlas are local. Dependencies and embedding
models may need downloads. The AI client and any external connectors determine which
parts of a session use cloud services.

### Will it know everything about me?

It works from what you have chosen to record and what the current permissions allow.
It should identify gaps, distinguish evidence from interpretation, and let you correct
its conclusions. Your values and decisions remain yours.

## Development and further reading

For development:

```sh
uv sync
uv run ruff check src tools tests
uv run ruff format --check src tools tests
uv run mypy src
uv run pytest tests
```

`pytest` also checks the repository rules (sizes, imports, guide command names, links) and
compares the engine with the reference data in `reference/`. Tests run on temporary vaults with
a temporary home folder, never open the private window, and fail if the real machine changed.
See [the testing guide](docs/testing.md) and [the open work](docs/roadmap.md). Keep personal records and credentials out of source
changes. The package retains the `uni-brain` distribution name and
`brain` Python module; the command is `unibrain`.

| Guide | What it covers |
|---|---|
| [Getting started](docs/guides/getting-started.md) | Setup and onboarding through your AI client. |
| [Managing your installation](docs/guides/managing.md) | Status, backups, restore, moving the vault, recovery, repairs, resets. |
| [Approvals and privacy](docs/guides/approvals-and-privacy.md) | Automatic work, chat decisions, the private window, client rules. |
| [Skills](docs/guides/skills.md) | The 60 skills, routing, and adding your own. |
| [AI clients](docs/guides/ai-clients.md) | What each client gets, sessions, and MCP for chat-only apps. |
| [AI startup instructions](docs/ai/START.md) | How an assistant should begin and handle incomplete setup. |
| [AI command contract](docs/ai/FOUNDATION.md) | Engine invariants, evidence, approvals, attribution, sensitive data, every command. |
| [Contributing](CONTRIBUTING.md) | Development setup and contribution expectations. |

Code is licensed under [Apache-2.0](LICENSE). See the
[documentation license](docs/LICENSE.md) for documentation terms. The optional documented
`sentence-transformers/all-MiniLM-L6-v2` embedding model is Apache-2.0 licensed.
