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

**Early public release · Actively developing**

**Start here:** [Install Obsidian](https://obsidian.md/download), then follow
[Getting started](#getting-started). Obsidian and completed onboarding are required.
UniBrain uses your existing AI client; it needs no separate generative AI API key.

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

You will use two places: **your terminal for installation and private password entry**,
and **your AI chat for onboarding and everyday work**. UniBrain does not include its own
AI chatbot; it gives your existing assistant tools and a shared memory.

### 1. Get ready

| You need | Why |
|---|---|
| [Obsidian](https://obsidian.md/download), installed locally | Opens your vault: the folder containing your notes and attachments. |
| Git and a local copy of this repository | Downloads the project and supports Git-backed history. |
| An AI client with local command access or MCP support | Runs UniBrain tools on the computer holding your vault. A regular chat window alone cannot access local files. |
| Internet for the first installation | Downloads Python, dependencies and, when needed, the local search model. |

From this repository's **Code** menu, copy its clone URL. In a terminal, replace
`<repository-url>` below with that URL, then run:

```sh
git clone <repository-url> UniBrain
cd UniBrain
```

Keep this **project folder** separate from your **vault folder**. For example,
`E:\UniBrain` can hold the software and `E:\UniBrainVault` your personal notes.
One installation connects to one vault; your AI clients share that same saved memory.

### 2. Run the installer and choose Setup

Run the command for your system from the project folder:

**Windows PowerShell:**

```powershell
.\setup.cmd
```

**macOS or Linux:**

```sh
sh ./setup.command
```

The script installs uv if needed, provisions Python and dependencies, and opens the
terminal management app. You do not need to install Python separately.
Choose **Setup → Start or resume setup**. Use the mouse or Tab and Enter to navigate.

Setup checks for Obsidian, asks where to keep your vault, and collects your name and
master password. Choose a folder outside the project. You can create a new vault or
initialize an existing Obsidian vault; conflicting UniBrain files stop setup rather
than being overwritten.

**Enter your password only in the private setup prompt.** Keep it safe: UniBrain cannot
recover it. Never paste it into an AI conversation.

Setup opens the vault in Obsidian automatically and displays an AI handoff prompt.
If Obsidian asks for a folder, select the vault folder you chose.

### 3. Continue in your AI client

Open the **UniBrain project folder** in your AI coding client. Use **Copy prompt** on
the setup handoff screen, then paste it into that client's chat. You can reopen the
prompt from **Setup → AI onboarding prompt** in management.

If you need a starting message instead, use:

```text
Continue my UniBrain onboarding. Read AGENTS.md, check onboarding progress,
and guide me through the remaining steps one question at a time.
Use only my answers. Ask for consequential decisions here in chat.
```

The assistant asks for your CV first; you can supply it or explicitly skip it. Under
the default field autonomy, validated facts supported by the CV can be saved without
another blanket approval. An existing review autonomy setting still asks in chat.
Your CV does not choose your values, privacy rules or AI permissions for you.

The assistant then asks for missing information and personal choices. Optional personal
questions may be declined; required configuration must be resolved. Approve, reject or
ask for revisions in the same chat. When everything is resolved, the assistant asks
for confirmation to finish onboarding. **You are ready when onboarding reports
`ready: true`.** Everyday vault tools and Atlas stay locked until then.

**If your client cannot run local commands:** choose the AI client configuration actions
in management's Setup screen. Preview the proposed configuration before applying it,
then reload the client. Supported clients can connect through MCP, a tool connection
between your AI app and the local engine. See [client setup](docs/INSTALL.md#clients-without-local-command-access).
UniBrain needs no separate generative AI API key; your client supplies model access.

### 4. Try your first real task

Once onboarding is complete, start with information you actually want to keep:

| Say this in your AI chat | What it does |
|---|---|
| "Save this idea: test the smallest useful version of my project first." | Creates a record from information you supplied. |
| "What have I saved about testing my project? Show the supporting notes." | Retrieves saved information with source references. |
| "Help me compare these two options using my recorded priorities." | Uses your saved context to help you think through a decision. |
| "Show my current permissions and explain what you can do automatically." | Makes your chosen boundaries visible. |

You can prefix a request with `--unibrain` to explicitly request UniBrain routing.
To browse your records visually after onboarding, run:

```sh
uv run unibrain dashboard open
```

Atlas is a local, read-only view. Use **Refresh vault** after changes.

### Return later or recover an interrupted setup

Run the setup script again to reopen management, or use `uv run unibrain manage` if
uv is available in your terminal. You can manage setup, backups, preferences and reset
scopes there. Your assistant can resume unfinished onboarding without starting over.

| If you see… | What to do |
|---|---|
| `setup-required` | Ask your assistant to check onboarding and explain the unfinished step. If installation or private password entry is needed, return to Setup in management. |
| `vault-unavailable` | The saved vault folder is missing or moved. Use **Vault** in management to locate it or explicitly choose another vault. A reset does not restore a manually deleted folder. |
| Tools or instructions from an older version | Reload the AI client or restart its MCP connection after updating. |
| A request for your password in chat | Keep the password private and use the local credential prompt instead. |

Reset scopes differ: clearing content, rebuilding a vault, and removing an installation's
vault and binding are separate choices. Ask for an exact preview and decide whether to
create an encrypted backup before approving removal. See the
[management and reset guide](docs/MANAGEMENT.md) and [approval guide](docs/APPROVALS.md).

For manual installation, client configuration, portable Obsidian, or moving a vault,
see the [installation guide](docs/INSTALL.md).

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

## Control, privacy, and approvals

UniBrain has two approval categories: **Automatic** and **Ask in chat**. The AI
handles routine work within your request and preferences. For a consequential
choice it explains what will change, asks you in the conversation, and carries out
that exact decision. You can approve, reject or ask it to rethink.

CV intake follows the same rules: explicitly supported facts can be imported
under field autonomy without a second blanket approval. Your values, privacy,
permissions and interpretations are separate choices. Task, session and standing
permissions can authorize repeated routine work within agreed limits.

Settings, protected proposals, onboarding completion and resets can be confirmed
in chat. Resets first show the exact removal scope and backup choice. There is no
separate browser approval service. Passwords are entered privately when encryption
needs them; never put them into chat. Privacy, purpose, schema and conflict checks
still apply. Chat consent is attested by your connected AI client.

See [the approval contract](docs/APPROVALS.md) for the command flow and safeguards.

## Skills and extensibility

The shipped workflows cover several kinds of work:

| Workflow family | Skills |
|---|---|
| Capture and learning | `capture`, `conversation`, `article`, `book`, `video`, `journal` |
| Recall and relationships | `ask`, `people`, `who-can-help`, `outreach` |
| Thinking and planning | `clarify`, `ideate`, `decide`, `critic`, `premortem`, `blindspots`, `specialist`, `apply` |
| Reflection | `aspire`, `mirror`, `portrait`, `weekly` |
| Upkeep and configuration | `garden`, `review`, `dial`, `setup` |
| Routing and extensions | `unibrain`, `skill-maker`, `skill-install` |

A skill combines a Markdown procedure with metadata describing its tools, record types,
and risk. Skills can be chained when a request needs several steps. Your corrections
can become routing preferences, while permissions continue to apply independently.

New workflows can use the existing type system and command contract. A generated skill
starts inactive; validation checks its metadata and examples. The owner decides whether
to install and enable it. A reusable procedure does not by itself create an always-on
background worker or a scheduled job.

## Technical overview

The engine is Python, with a shared command registry and dispatcher for CLI and MCP
operations. Setup gates and command policies sit in that path. The local dashboard
also checks initialization before returning vault data.

| Component | Responsibility | Source |
|---|---|---|
| Interfaces | CLI, MCP, terminal management app, chat decisions, dashboard | [`src/brain/interfaces/`](src/brain/interfaces/) |
| Initialization | Obsidian detection, vault binding, creation, onboarding state | [`src/brain/onboarding/`](src/brain/onboarding/) |
| Records and schema | Typed records, templates, validation, identity and links | [`src/brain/core/`](src/brain/core/) |
| Retrieval | Indexed search, context walks, purpose and visibility filtering | [`src/brain/index/`](src/brain/index/), [`src/brain/read/`](src/brain/read/) |
| Meaning search | Optional local embeddings with a built-in hashing fallback | [`src/brain/meaning/`](src/brain/meaning/) |
| Writes and history | Capture, edits, proposal review, change logs and undo | [`src/brain/write/`](src/brain/write/), [`src/brain/history/`](src/brain/history/) |
| Rules and sensitive data | Policy, roles, settings, secret storage and disclosure | [`src/brain/agency/`](src/brain/agency/), [`src/brain/secrets/`](src/brain/secrets/) |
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

Optional local sentence embeddings run through FastEmbed. A configured model may need
an initial download. When no model is configured or available, `hashing-v2` provides
word and spelling matching. Check the reported `meaning_backend` rather than assuming
semantic retrieval is active. Current documented model selection focuses on English.

### Three kinds of information

The record model distinguishes **memory** (facts and events), **model** (interpretations
and beliefs), and **agency** (rules, roles, and authority). The seat designation adds
protection to chosen values and aspirations. This keeps an interpretation, its evidence,
and the authority to act on it separately inspectable.

### Inspecting and operating the project

After onboarding, examples of direct commands include:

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
- **Search has limits.** The hashing fallback does not offer the same meaning matching
  as a sentence embedding model, and multilingual retrieval is not established by the
  documented English model choice.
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
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy
uv run pytest tests
```

Initialization tests use temporary vaults and local settings. Keep personal records and
credentials out of source changes. The package retains the `uni-brain` distribution name
and `brain` Python module; the main user-facing command is `unibrain`.

| Guide | What it covers |
|---|---|
| [Management and resets](docs/MANAGEMENT.md) | Terminal screens, backups, recovery and removal scopes. |
| [Approvals](docs/APPROVALS.md) | Automatic work, chat decisions and safeguards. |
| [Installation and setup](docs/INSTALL.md) | Setup, client configuration, one-vault binding, repair, and migration. |
| [Everyday use](docs/simple/README.md) | Basic usage, approvals, reflection, and maintenance. |
| [AI startup instructions](docs/ai/START.md) | How an assistant should begin and handle incomplete initialization. |
| [AI command contract](docs/ai/FOUNDATION.md) | Engine invariants, evidence, approvals, attribution, and sensitive data. |
| [Local tracing](docs/tracing.md) | Optional local observability. |
| [Contributing](CONTRIBUTING.md) | Development setup and contribution expectations. |

Code is licensed under [Apache-2.0](LICENSE). See the
[documentation license](docs/LICENSE.md) for documentation terms. The optional documented
`sentence-transformers/all-MiniLM-L6-v2` embedding model is Apache-2.0 licensed.
