"""Ask the owner privately: a small window first, the owner's own terminal next.

Used for the master password, backup passwords, a vault's password when switching to it,
credentials, and the Confirm click for irreversible steps (D19). The AI can start these only
while applying a decision the owner gave in chat, and the value or click goes from the owner
straight into this process. The window's wording is fixed by kind; ``subject`` is engine data
(a path or a name) shown as a labelled field.
"""

import os
import sys
from pathlib import Path

from brain.secrets import terminal, window
from brain.secrets.store import SecretStoreError

OWNER_TERMINAL = (
    "No private window could open here. Ask the owner to run "
    "`uv run unibrain setup_apply master-password` in their own terminal."
)


class NeedsOwnerTerminal(SecretStoreError):
    """Neither a private window nor a private terminal prompt is available to this process."""


def _has_display() -> bool:
    if sys.platform in {"win32", "darwin"}:
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


NO_WINDOW = (
    "No private window could open here. Ask the owner to run this same step in their own "
    "terminal, where UniBrain asks them directly."
)
TWICE = frozenset({"backup-new", "credential"})
# Whether a typed answer in this terminal may stand in for the window. The CLI sets it only for
# the owner's own calls (no ``--client``): an AI client's shell may look like a terminal, and an
# AI must never type the Confirm or a password itself.
TYPED_FALLBACK: bool = False


def ask_secret(kind: str, subject: str) -> str | None:
    """A backup password, vault password or credential; None when the owner cancelled."""
    if _has_display():
        try:
            return window.ask({"mode": "secret", "kind": kind, "subject": subject}, timeout=600)
        except SecretStoreError:
            pass
    if TYPED_FALLBACK and terminal.interactive():
        return terminal.prompt(
            f"{kind.replace('-', ' ').capitalize()} for {subject}: ", confirm=kind in TWICE
        )
    raise NeedsOwnerTerminal(NO_WINDOW)


def confirm(operation: str, lines: list[str]) -> bool:
    """The owner's Confirm click for an irreversible step; False when they cancelled."""
    if _has_display():
        try:
            notice = {"mode": "confirm", "operation": operation, "lines": lines}
            return window.ask(notice, timeout=600) == "confirmed"
        except SecretStoreError:
            pass
    if TYPED_FALLBACK and terminal.interactive():
        print(operation, *(f"- {line}" for line in lines), sep="\n")
        return input("This cannot be undone. Type CONFIRM to continue: ").strip() == "CONFIRM"
    raise NeedsOwnerTerminal(NO_WINDOW)


def ask_new_password(vault: Path) -> str | None:
    """The new password, or None when the owner cancelled."""
    if _has_display():
        try:
            return window.ask({"mode": "new", "vault": str(vault)}, timeout=600)
        except SecretStoreError:
            pass  # no window toolkit or display after all: try the terminal
    if terminal.interactive():
        return terminal.prompt(f"New master password for {vault}: ", confirm=True)
    raise NeedsOwnerTerminal(OWNER_TERMINAL)
