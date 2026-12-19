"""What a reader may see of a note, by its sensitivity.

One rule for every read path (`find`, `read`, and `context`), so they can never disagree:

* ``public`` and ``personal``: everything (**full**);
* ``confidential``: everything if this session allowed confidential notes, otherwise only the
  ID, type and title (**title**); its text isn't even searched, because a match would reveal
  what it says;
* ``secret``: its properties (the metadata describing the secret) but never its text (**meta**),
  whatever the session allows. Secret values live encrypted in the secret store and are
  released only through an approved request.

The local CLI can authorize one command with the master password. MCP grants require local
owner approval and are limited to one stateful session, one stated purpose, and a short expiry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Visibility(Enum):
    FULL = "full"
    META = "meta"  # properties only
    TITLE = "title"  # ID, type and title only


@dataclass(frozen=True)
class Access:
    """What the current session may see."""

    confidential: bool = False
    note_key: bytes | None = field(default=None, repr=False)


LOCKED = Access()
TITLE_ONLY_FIELDS = ("id", "type", "title", "sensitivity")


def visibility(sensitivity: str, access: Access = LOCKED) -> Visibility:
    if sensitivity == "secret":
        return Visibility.META
    if sensitivity == "confidential" and not access.confidential:
        return Visibility.TITLE
    return Visibility.FULL


def withheld_reason(level: Visibility) -> str | None:
    if level is Visibility.TITLE:
        return (
            "confidential: only the title and type are shown to an AI; the owner reads it in "
            "Obsidian. Only an MCP session can ask for time-limited access "
            "(request_confidential); CLI sessions never hold it"
        )
    if level is Visibility.META:
        return "secret: only its properties are shown; values come only from the secret store"
    return None
