# Skills

A skill is a short, tested procedure your AI follows for one kind of request. You do not need to
name skills: say what you want and the `unibrain` router picks one (or asks you when two fit).
Start a message with `--unibrain` to ask for routing explicitly, or "use NAME" to pick one.

## The skills

| Family | Skills |
|---|---|
| Capture | `capture`, `conversation`, `article`, `book`, `video`, `journal`, `inbox`, `import` |
| Recall and people | `ask`, `people`, `who-can-help`, `outreach`, `follow-ups`, `introductions`, `dates` |
| Learning | `paper`, `course`, `flashcards`, `research` |
| Thinking and deciding | `clarify`, `ideate`, `decide`, `critic`, `premortem`, `blindspots`, `specialist`, `values-check` |
| Work and projects | `meeting-prep`, `meeting-notes`, `project-status`, `retrospective`, `goals-review`, `job-search`, `apply` |
| Writing | `draft`, `essay-outline`, `statement` |
| Daily flow | `daily-brief`, `end-of-day`, `habits` |
| Reflection | `aspire`, `mirror`, `portrait`, `weekly`, `monthly-review`, `quarterly-review`, `gratitude` |
| Life admin | `documents`, `travel`, `health-log` |
| Vault care | `garden`, `dedupe`, `link-suggest`, `stale-review` |
| Setup and settings | `setup`, `review`, `dial` |
| Routing and extensions | `unibrain`, `skill-maker`, `skill-install` |

`health-log` saves each entry as a confidential note after confirming it with you; the AI then
sees only titles (you read the entries in Obsidian), and it never diagnoses or gives medical
advice. `documents` records where documents are kept and their dates, never ID numbers or
passwords (those go into a credential you type privately). Both are labelled high risk: the
label is shown when skills are listed and reviewed; it does not by itself make the engine ask.
Every skill's file says when to use it, when not to, its steps, what it saves and when it asks
you; see
[the shipped skills](../../template/_brain/skills/).

## How routing works

Each skill's `unibrain.yaml` lists the commands it may use, the record types it may write, its
risk, and its **triggers**: patterns that route a request to it, each with a rank. The engine
holds no skill-specific patterns, so a new skill needs no engine code. Skills you add always
rank after the shipped ones, so an installed pack cannot take over their requests.

## Adding your own

1. **Describe the workflow** ("whenever I mention a paper, save its claims"). The `skill-maker`
   skill drafts it with `skills draft`, optionally from a template (capture, ask, review or
   planner), which brings sensible commands, record types and shared procedures.
2. **The draft is checked** before it exists: at least three examples, a readable size, and
   every example routing to it. Drafts start inactive.
3. **Install it** with `skills install`: the AI shows a preview and you decide in chat. Packs
   from authors you have not trusted are installed disabled.
4. **`skills sync`** copies it to where your AI clients find skills.

`skills test FOLDER` runs the same checks on any skill or pack, and flags text that tries to
talk an AI out of UniBrain's rules.
