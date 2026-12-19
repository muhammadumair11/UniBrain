"""The index: a derived SQLite database of notes, links and keywords.

The vault's files are the truth; the index is a fast, disposable view of them, stored in
``_brain/index/brain.sqlite`` (never committed to git). It holds:

* ``files``: every file the engine sees, with size, modification time and SHA-256;
* ``notes``: one row per note: ID, type, title, layer, sensitivity, status, dates, the
  properties as JSON, and any problem reading it;
* ``tags`` and ``aliases``;
* ``links``: every link in a note, from a property (a typed relation when the property is a
  declared relation field) or from the body (``mentions``), with its resolution: the note
  it points to, or ``missing`` / ``ambiguous`` with the candidates (never guessed);
* ``notes_fts``: an FTS5 keyword index over title, aliases, tags and body, accent-insensitive.

**Refreshing** compares each file's size and modification time with the index, hashes only the
files that look different, and re-reads only those whose content really changed. Links are then
re-resolved across the whole vault, because a new or renamed note can change where an existing
link points. A **full rebuild** runs the same steps on an empty database and swaps it in
atomically, so incremental and full results agree by construction, and rebuilding twice gives
the same rows. Nothing in the index depends on the time it was built.

The index never changes a note; it writes only inside ``_brain/index/``. Refreshing holds
the vault write lock, so it never reads a note half-way through an engine write.

``schema`` holds the tables and paths, ``extract`` turns a note into rows, ``sync`` refreshes the
index, and ``reads`` opens it for reading through ``Index``, one handle per command.
"""

from brain.index.store.extract import _relation_for as _relation_for
from brain.index.store.extract import _sensitivity as _sensitivity
from brain.index.store.reads import Index as Index
from brain.index.store.reads import catalog_from_index_path as catalog_from_index_path
from brain.index.store.reads import dump as dump
from brain.index.store.schema import INDEX_FILE as INDEX_FILE
from brain.index.store.schema import SECRET_METADATA as SECRET_METADATA
from brain.index.store.schema import IndexUnavailableError as IndexUnavailableError
from brain.index.store.schema import RefreshReport as RefreshReport
from brain.index.store.schema import fts5_available as fts5_available
from brain.index.store.schema import index_path as index_path
from brain.index.store.sync import catalog_from_index as catalog_from_index
from brain.index.store.sync import refresh as refresh
