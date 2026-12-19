# Importing and reusing original documents

UniBrain can copy an original into its vault, register an edition, find it later and return
the same verified file. An existing CV, cover letter, template or certificate can be reused
without regenerating it. Original source files are copied and remain untouched.

## Migration and originals

Use `session_start --mode migration` to transfer knowledge. No originals are accepted in
that session. In ordinary AI sessions, copying Markdown or files under an Obsidian or
UniBrain vault marker requires a separate per-file chat decision. A batch containing
such a file stops before processing that page. A changed original needs a fresh preview.
Unmarked exports may be indistinguishable from ordinary documents, so always declare
migration before processing them.

## Everyday use

Ask your assistant to import a supplied file, naming its purpose and edition. The engine's
`document import` command accepts a local path and registration content. For example:

```json
{
  "path": "C:/Documents/employment-cv.pdf",
  "content": {
    "title": "Employment CV - reviewed edition",
    "kind": "cv",
    "edition": "reviewed",
    "family": "employment-cv",
    "variant": "English PDF",
    "sensitivity": "personal"
  }
}
```

`document find` accepts metadata filters and an optional keyword query. `document versions`
lists a family. `document get` accepts a document reference or filters and verifies the
attachment and its immutable recovery object before returning a local file descriptor.
The descriptor includes the original filename, format, size and SHA-256 in its document
metadata. No file is reconstructed from generated text.

Choose a preferred edition explicitly with `document prefer`. Importing never automatically
marks an edition preferred or final. If several editions match and there is no single scoped
preference, retrieval lists the candidates. Modification times do not decide which CV is current.
Use a common family and edition for paired PDF/DOCX formats, with distinct variants. Filter by
media type or variant when selecting a format; two preferred formats can still be ambiguous.

Register a revision separately and supply its `previous` link. Ordinary metadata edits cannot
replace a managed original's file, hash or sensitivity. Legacy file-only registrations remain
readable; they have no original import hash against which to detect earlier edits.

Purpose-limit changes also require a derivative-aware migration. Persistent text indexing
refuses purpose-limited originals; use ephemeral extraction for these. Editing privacy directly
in Obsidian requires reviewing any separately retained copies and derivatives too.

## Formats and text

The default original-file limit is 100 MiB. PDF, DOCX, XLSX, images, text, Markdown, LaTeX and
ZIP bundles receive format checks where supported. Other permitted formats are retained as
opaque `application/octet-stream` assets. Executables, scripts, credential containers, hidden
files, linked sources and protected runtime directories are refused. ZIPs are retained intact;
import never runs their contents. Retaining an opaque original does not establish that its
contents are safe to execute or that they were read.

`document text` optionally extracts local text, reporting extracted, no-text, unsupported,
missing-extractor or failed. DOCX includes paragraphs/tables and auxiliary text parts; XLSX
reports cell coordinates and stored values/formula text without calculating formulas or
following external links. Image OCR is outside this feature. PDF extraction requires the
optional `documents` extra (`uv sync --extra documents` for contributors); original retrieval
does not require it. The PDF reader uses [pypdf's text extraction](https://pypdf.readthedocs.io/en/stable/user/extract-text.html).

Text responses default to three units and 4,000 characters each. Use `start`/`limit` for page,
sheet or part units and `text_offset`/`text_limit` for longer units. Responses include explicit
next offsets and total counts; a tool response-budget warning still means to narrow the request.

Extraction runs in a separate process with a 20-second deadline and a sampled 512 MiB memory
watchdog. Container readers limit expanded input to 32 MiB and 2,048 members; outputs are capped
at two million characters and 500 page/part units, and workbooks at 100,000 cells. Watchdog
sampling is not an operating-system allocation guarantee. Truncated unit lists are reported as
failed rather than silently accepted. Derived text may lose layout; consult the original.

`document index-text` explicitly saves a public/personal extraction once per asset and extractor
version as an ordinary source record. Normal search, visibility, write policy and history apply.
`document find` can then match its text. Search returns at most the underlying search engine's
100 matching derivatives; narrow queries for large libraries. Confidential extraction stays
ephemeral and is not persistently indexed by this command.

## Privacy and delivery

Public/personal originals are normal Obsidian attachments under `Attachments/Documents`.
New imports are grouped by sensitivity and document kind, for example
`Personal/CVs/employment-cv.pdf` or `Public/Reports/annual.pdf`. The default kind goes
in `Other`. Different files with the same name get a number such as `annual (2).pdf`.
Existing links keep their original paths. Encrypted files use opaque filenames inside
`Confidential` to keep titles and document kinds private.
History retains separate immutable objects under `_brain/assets/objects`; editing a visible
attachment does not mutate its recovery original. Retrieval refuses modified or missing bytes.

Confidential imports follow existing encrypted-note policy: an actual unlocked owner must create
them. The assistant cannot impersonate the owner to import encrypted records. Their bytes and
registration are encrypted, including history; no plaintext original enters vault attachments.
An assistant with an active purpose-bound confidential grant can retrieve a verified temporary
copy. Locking or expiry removes the engine's temporary copy; it cannot erase a copy a client has
already saved elsewhere. After a crash, expired scratch files are retried at MCP startup.

Local CLI/stdio retrieval returns a local-file descriptor. HTTP MCP currently reports
unsupported delivery instead of returning a server-local path as a downloadable file. It does
not create a public URL. Tool annotations distinguish reads from import, indexing and temporary
delivery; client approval policies still apply. Sending a document to an external service is
a separate authorized action. The dashboard retains its existing 25 MiB supported-format limit;
local document descriptors support originals up to the 100 MiB import limit.

## Batches, recovery and existing vaults

`document import-plan` inventories an explicitly supplied directory and reports rejected files,
byte totals and a source-bound plan. Plans expire after 24 hours and support up to 5,000 files.
`document import-run` processes up to 100 items per batch, returning a next cursor and receipts.
Keep the plan and receipts in the client; the command does not create an independent task ledger.
Complete plans must fit the response budget (24,000 bytes by default; `max_bytes` can raise it
to 256,000). Split larger inventories into selected directories or source groups. Oversized plans
fail instead of returning a truncated plan that cannot be executed.
Rerunning an unchanged edition is a no-op. Changed sources require a new plan; protected proposals
pause a batch for normal review. Plans and their digests do not grant permission.

For existing recognized `base64-zlib` migration sources, `document recover-plan` takes explicit
source references and verifies ordered payload-record identities. `document recover-run`
decodes bounded batches, verifies complete SHA-256 and size, and registers historical originals
through ordinary import. New records link back to their archive sources; existing catalog links
remain valid and backlinks expose the recovered edition. No preference/current-status is guessed.
Encoded sources and old-vault files remain untouched. Keep returned receipts; repeat recovery
reuses already registered originals. Catalog rewriting and encoded-payload deletion remain separate
reviewed work.

`document schema` checks whether an existing vault has the optional asset field. Use the reviewed
`document schema-upgrade` to add it and the new document kinds while preserving custom fields.
No automatic schema replacement occurs during import.

An interrupted binary transaction blocks further writes until `document recover` previews and
settles it. Recovery checks current files and refuses to overwrite subsequent owner edits. Undo
reverses registration and attachment publication together, retaining a shared attachment when
another live record needs it. Recovery objects remain for history; there is no automatic binary
garbage collection. Ordinary attachment cleanup refuses assets retained by history or proposals.
Deleting/forgetting a registration does not erase its original bytes or immutable recovery objects;
dedicated asset erasure is outside this release.

Encrypted backups now write streaming version 2 envelopes using temporary ZIP files, preserving
managed assets and recovery objects without buffering the library in memory. Restore also reads
legacy version 1 backups. Plaintext temporary delivery/staging is excluded. Backup files grow
with originals and recovery copies. Git is optional and is never initialized by import.
