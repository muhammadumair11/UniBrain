"""Changing existing notes: fields, sections, dated entries, links and renames.

Every operation follows the same rules:

* The note can be named by its **ID**, its **vault path** or its **title** (as a link would
  name it). An ambiguous title is refused with the candidates, never guessed.
* Only what the operation is about changes (surgical edits), plus the `updated`
  field, which the engine keeps current.
* The result is validated. A change is refused only for problems **it** introduces; problems the
  note already had (perhaps from the owner's own edits in Obsidian) don't block unrelated edits.
* Fields the engine owns (`id`, `type`, `created`, `updated`, `type_version`, `source`) can't be
  set through an edit.
* Every change is logged with full before and after text, so it can be undone exactly.
  Setting a field to the value it already has is not a change and is not logged.
* Each write is judged and applied by the caller's unit of work (`brain.write.unit`).

``base`` loads notes and commits edits; ``fields``, ``body`` and ``links`` hold the operations.
"""

from brain.write.edit.base import ENGINE_OWNED as ENGINE_OWNED
from brain.write.edit.base import EditResult as EditResult
from brain.write.edit.base import locate as locate
from brain.write.edit.body import append as append
from brain.write.edit.body import update_section as update_section
from brain.write.edit.fields import resolve_prediction as resolve_prediction
from brain.write.edit.fields import revisit as revisit
from brain.write.edit.fields import update_field as update_field
from brain.write.edit.links import link as link
from brain.write.edit.links import rename as rename
