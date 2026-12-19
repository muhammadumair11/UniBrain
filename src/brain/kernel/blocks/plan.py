"""Preview, digest, decide: the checks every chat-approved action goes through.

A consequential action is first written down as a packet: what will happen (the preview), a
digest of the state it was planned against, and an expiry. The owner decides in chat, the AI
relays the owner's exact words, and the action runs only if the packet is unchanged, still
pending, not expired, and the words are a clear yes. Chat actions and setup share these checks;
each keeps its own store, its own identifier prefix and its own error type.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any
from uuid import uuid4

from brain.kernel.blocks.digest import sha256_json

CHOICES = frozenset({"approve", "reject", "rethink"})
LIFETIME = dt.timedelta(minutes=30)

STALE = "This action changed or was already decided. Prepare it again."
EXPIRED = "This action expired. Prepare a fresh preview."
NO_ASSENT = "Relay the user's explicit decision; do not invent assent."
BAD_CHOICE = "Choose approve, reject or rethink."


def clear_assent(confirmation: str) -> bool:
    """True only for a plain, unqualified yes; any hedge, question or condition is not assent."""
    text = confirmation.strip().casefold()
    agreement = re.match(
        r"^(?:yes|yeah|yep|sure|approved?|i approve|(?:please )?go ahead|"
        r"please proceed|looks good|that(?:'s| is) correct)\b",
        text,
    )
    qualifier = re.search(
        r"\b(?:no|not|don['\u2019]t|wait|hold|unless|except|but|if|only|maybe|later|"
        r"reject|cancel|change|remove)\b|[?\n]",
        text,
    )
    return bool(agreement and not qualifier and len(text) <= 1000)


def digest(packet: dict[str, Any]) -> str:
    """The digest of a packet, computed without its own ``digest`` field."""
    return sha256_json(
        {k: v for k, v in packet.items() if k != "digest"}, sort_keys=True, default=str
    )


def new_id(prefix: str) -> str:
    """``<prefix>_`` and 32 hex digits; each store uses its own prefix."""
    return f"{prefix}_{uuid4().hex}"


def valid_id(identifier: str, prefix: str) -> bool:
    body = identifier.removeprefix(prefix + "_")
    return (
        identifier.startswith(prefix + "_")
        and len(body) == 32
        and all(c in "0123456789abcdef" for c in body)
    )


def expiry(now: dt.datetime | None = None) -> str:
    return ((now or dt.datetime.now(dt.UTC)) + LIFETIME).isoformat()


def seal(packet: dict[str, Any]) -> dict[str, Any]:
    """Add the digest that a decision must quote back."""
    packet["digest"] = digest(packet)
    return packet


def stale(
    packet: dict[str, Any], expected_digest: str, now: dt.datetime | None = None
) -> str | None:
    """Why this packet can no longer be decided, or None when it still can."""
    if (
        packet["status"] != "pending"
        or packet["digest"] != expected_digest
        or digest(packet) != expected_digest
    ):
        return STALE
    if (now or dt.datetime.now(dt.UTC)) >= dt.datetime.fromisoformat(packet["expires_at"]):
        return EXPIRED
    return None


def unclear(choice: str, confirmation: str) -> str | None:
    """Why the relayed decision cannot be used, or None. A bad choice is an input error."""
    if not confirmation.strip() or (choice == "approve" and not clear_assent(confirmation)):
        return NO_ASSENT
    return None
