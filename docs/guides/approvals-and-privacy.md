# Approvals and privacy

UniBrain works in two modes: the AI does routine work **automatically**, and **asks you in chat**
when its permission rules require approval. A few irreversible steps add a private step
that only you can take.

## Automatic work and decisions in chat

- Routine work within your request and permissions (saving a note you dictated, linking it,
  searching) happens automatically.
- Changes requiring approval under your policy come back as a preview:
  the AI explains what changes and what stays, asks you, and carries out your exact decision.
  You can approve, reject or ask it to rethink.
- Your permission level is a preset you choose during onboarding and can change later:
  **Careful**, **Balanced** or **Hands-off** (`permissions presets` shows them).

| Preset | What can apply automatically, subject to other policy checks |
|---|---|
| Careful | Creating and appending memory records; model records and updates, links, transitions and deletes ask. |
| Balanced | Everyday memory records; model records such as goals and decisions ask. |
| Hands-off | Memory and model records; agency and seat records, patterns, deletes and sensitivity changes still ask. |

Roles, privacy restrictions, delegation, session state and evidence safeguards can further
restrict an action. Settings and installation operations have their own approval requirements.

Chat decisions are attested by your AI client: UniBrain records the words it relays, but it
cannot prove who typed them. That is why the steps below exist.

## The private window

A small UniBrain window opens on your screen when a step needs:

- **a password or credential**: the master password, a backup password, a credential value;
- **your Confirm click** for an irreversible step: deleting the vault, a full reset, restoring
  a backup, deleting a backup, or switching to another vault.

The window opens only after you decided in chat, its wording comes from UniBrain (never from
the AI), Cancel is the default button, and it says plainly that your AI client cannot confirm
for you. If the window cannot open (a computer with no screen), the step stops and names the
one command you run in your own terminal instead.

What the window does **not** do: it guards UniBrain's own commands. An AI with full shell
access could still edit or delete files directly. The client rules below are the layer
against that, together with your AI client's own approval prompts.

## Client rules for your vault

During setup you can accept rules for AI clients opened in your vault (decided in chat):

| Client | Rule |
|---|---|
| OpenCode | Messaging tools ask before sending; `edit: deny` stops direct edits to vault files. |
| Claude Code | Messaging tools ask before sending; `Edit`, `Write` and `NotebookEdit` are denied in the vault. |
| Gemini CLI | Its file-writing tools are hidden from the model (best effort; Gemini also asks before edits). |

A rule you already set yourself for the same tool is left alone.

## Privacy

- Your vault, its indexes and the engine stay on your computer. Your AI client decides which
  parts of a conversation use cloud services.
- Notes marked **confidential** show only their title and type to the AI working through the
  command line; you read them in Obsidian. `health-log` saves its entries as confidential.
- An active MCP session can request temporary confidential access for a stated purpose. It
  requires your chat decision and private password input; strict privacy blocks it. The grant
  expires and can be revoked with `lock`. CLI AI sessions do not receive this access.
- Passwords and credential values never pass through chat, and the AI never sees them.
- Nothing is sent anywhere by UniBrain itself; messaging is always the AI client's tools, and
  those ask first under the rules above.

### Personal health entries

For a health log, ask before submitting the entry. Use a confidential note tagged
`health` with the owner's wording in the body. UniBrain requires chat review for
AI writes with health tags and for some common health signals in notes, journals
and captures. An automatic grant cannot remove this review. Say that an entry is
pending until the exact proposal has been approved and applied. The wording checks
cannot identify every possible description of a health issue. Keep the explicit tag.
