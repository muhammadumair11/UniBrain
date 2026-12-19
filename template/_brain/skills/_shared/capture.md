# Shared capture procedure

For migration, the information-only import skill takes priority. Do not create sources, copy files or save excerpts.

This procedure applies to every capture skill.

When saving research, put the explanation in the record's `sections` as well as filling
properties. For a web source include its URL, summarize the main argument in Summary,
and explain the evidence and limits in Key points. Leave My thoughts for views the owner
actually expressed. For a synthesis use Notes with citations. Read back applied bodies
and report gaps when evidence is unavailable. Never infer findings from a title alone.

1. Start the session once with `session_start`. Read the applicable permissions and dial.
   Use `template` for each record type and `find` and `read` to reuse existing sources,
   people and projects. Read returned errors and warnings before continuing.
2. Establish the source, speaker, date and medium from the supplied material. Keep a file,
   page or message reference and pass it as `origin`. For connected apps, save content only
   when the owner explicitly requests it.
3. Resolve every person mention with `resolve_people` before assigning a relationship.
   A `known` match supplies the exact record path. Confirm `likely` and `similar` matches.
   For `ambiguous`, show candidates and ask which person is intended. Never choose one by
   score. For `unknown`, ask who the person is, how they are known and what they do.
   If the owner explicitly skips identification, create an `unconfirmed: true` person using
   only supplied information. During unattended gardening, defer unresolved identities.
4. Extract one statement per `idea`, using `statement`, `kind`, `from_source` and `about`.
   Preserve attribution and uncertainty in the statement. A tentative suggestion remains
   tentative, a reported belief stays attributed, and missing dates stay unknown. Use
   `confidence` only when there is a basis for it. Mark owner-authored takeaways in Notes.
   Record new facts about an existing person as dated, attributed ideas with `about` pointing
   to that person and `from_source` pointing to this capture's source. This keeps those facts
   within the capture's single undoable change.
5. Capture the cognitive cycle when the material supports it. Use `arising` for reported
   feelings or thoughts, `intent` for intentions with `arose_from`, `decision` for choices,
   `action` for completed activity with `for_intent` or `for_decision`, and `event` for outcomes.
   An action's `outcome` can link to the event. A reflective journal uses `reflects_on`.
   Read templates for required fields and valid initial states. Preserve unknown details
   in prose instead of fabricating dates, confidence values or completed actions.
   For an existing aspiration, consult the owner's `looks_like` criteria. Add
   `supports_aspirations` to a dated action or event, or a task with `completed_on`,
   when the reported outcome clearly fulfills a criterion. Use `missed_aspirations`
   for an explicitly reported miss. Leave both blank if the outcome or its connection is unclear.
6. Use `similar` and read the candidate notes before adding meaningful links. Use exact
   paths for names shared by several records. Keep conflicting accounts attributed and
   sourced. Link to the relevant existing project or goal through fields the template allows.
7. Send one `capture` call containing all new records. Put referenced records before records
   that refer to them, for example people, source, ideas, intent, decision, event, action,
   reflection. Reuse existing records by path. Include links to later records only after
   their actual paths are known. The batch accepts at most 50 records. If more are needed,
   explain the boundary and agree smaller source-based captures with the owner.
   For a direct owner message, pass the original text being captured as `owner_text` and
   one passage per record in the parallel `excerpts` array. When the batch has an owner-authored
   source record, such as a conversation or journal, keep the full passage being captured on
   that record and use shorter excerpts on its derived records. Copy the words exactly,
   including uncertainty and negation. Use `null` for inferred or administrative records and
   omit both arguments when there is no owner passage. The `capture_excerpt` property holds
   the exact passage. Summaries and interpretations belong in the record's ordinary fields.
   Save only the wording relevant to that record and apply the note's sensitivity and use limits.
   Omit both arguments for pasted third-party text, imported material and connected sources.
   Keep the appropriate source reference.
8. Inspect the result. An invalid or refused record prevents the batch from being written.
   Records connected by links to a record requiring review are reported as proposed. Unrelated
   records can apply immediately. Report the applied change ID and any
   proposal ID accurately. Check warnings for unresolved or ambiguous links and resolve them
   before reporting the capture complete. If a response is lost, inspect `history` and `find`
   before retrying so the same material is not captured twice.
9. Report the records created and their source in a concise reply. Each applied group has
   one change ID the owner can undo. Keep subsequent edits to existing records as
   separately requested work with their own change IDs.

## Examples

| Input | Records and relationships |
|---|---|
| A conversation where a colleague suggests a possible supplier | Conversation, attributed tentative idea, `about` the resolved person, and an intent only if the owner expresses one |
| A research article with two findings | Source with `kind: paper`, URL or supplied reference, two ideas linked by `from_source`, and links to relevant projects |
| A project reflection about trying a prototype | Journal, reported arising, intent, decision where supported, completed action and observed event, all linked using their templates |

Names, sources, dates and relationships in worked examples are fictional. Test engine behavior
with temporary vaults. Model extraction quality is measured separately using labelled inputs.
