"""Turn expected exceptions into failure envelopes.

``BrainError`` subclasses carry their own code and fix. The built-in fallbacks keep the old
order: a missing entry, an uninterpretable value (with the engine's own message when the engine
raised it), then storage problems, whose detail only the owner sees.
"""

import sqlite3
import traceback
from pathlib import Path

from brain.app.call import Call, Next
from brain.index.store import IndexUnavailableError
from brain.kernel.envelope import Envelope, failure
from brain.kernel.errors import BrainError


def middleware(call: Call, next: Next) -> Envelope:
    try:
        return next(call)
    except BrainError as exc:
        return failure(exc.code, str(exc), exc.fix)
    except KeyError:
        return failure(
            "not-found",
            "The requested entry does not exist.",
            "Check the reference or change ID and retry.",
        )
    except ValueError as exc:
        return failure(
            "bad-value",
            _own_message(exc) or "The command could not interpret an input or vault value.",
            "Check argument formats and run unibrain check if the problem persists.",
        )
    except (OSError, sqlite3.Error, IndexUnavailableError) as exc:
        owner = call.session.owner
        detail = str(exc) if owner else "The vault operation could not be completed."
        return failure("vault-io", detail, "Check vault access and try again.")


PACKAGE = Path(__file__).resolve().parents[2]  # src/brain


def _own_message(exc: Exception) -> str | None:
    """The engine's own explanation, written for the reader (such as which values are
    allowed). A library's message is not shown: it may quote internal details."""
    frames = traceback.extract_tb(exc.__traceback__)
    if not frames or not str(exc):
        return None
    last = frames[-1]
    # Only a message the engine wrote itself: raised by a `raise` line in the engine. A builtin
    # failing inside engine code (int(), fromisoformat()) may quote a value from a note.
    engine = Path(last.filename).resolve().is_relative_to(PACKAGE)
    return str(exc) if engine and (last.line or "").lstrip().startswith("raise") else None
