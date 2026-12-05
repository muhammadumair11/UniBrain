# Start UniBrain

This project uses the AI already provided by the client. No model API key is required.
For using UniBrain, run `uv run unibrain onboarding` first from the source checkout.
If dependencies are missing, ask the owner to run `setup.cmd` (Windows) or
`./setup.command` (macOS/Linux) in their own terminal.

Obsidian installation, one configured vault, and completed onboarding are mandatory.
Explain `setup-required` responses and guide the returned `next_action`. Do not continue
normal vault work until `ready` is true. Do not bypass the engine with file writes,
another vault path, environment variables, made-up answers, or owner impersonation.

For installation, ask the owner to run `uv run unibrain setup` locally. They choose the
vault folder, enter their master password privately, and open that folder in Obsidian.
Do not ask for passwords in chat. Setup automatically resumes after interruptions.

During onboarding, use `types` and `template` to prepare answers. Use `onboarding_submit`
to create a record answering a pending item and `onboarding_edit` to update its fields.
First ask for the user's CV or an explicit skip. Use onboarding_cv to import only
supported facts with exact excerpts under the shared autonomy policy. Ask only
missing questions and personal choices one at a time. Record only supplied facts.
For consequential changes, explain the complete proposal in readable language and
relay the user's actual decision with review confirm/review decide and its digest.
Use action decide for command previews, including final onboarding confirmation.
All approval decisions happen in chat. Never send the user to an approval terminal
or browser. Optional items can be explicitly declined; required choices cannot be
skipped. Credentials still require private input, never chat.

One installation binds to one vault. Normal commands never need `--vault PATH`.
Use `session_start` after setup is ready. Follow `docs/ai/FOUNDATION.md` and use engine
commands for all vault writes. Local development on the engine remains separate from
using the product; do not run setup against the contributor's own files during tests.
