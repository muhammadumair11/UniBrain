"""Read master passwords and values from an owner-controlled terminal."""

import getpass
import sys
import warnings

from brain.secrets.store import SecretStoreError


def interactive() -> bool:
    """True only when a person can type at this terminal.

    AI coding assistants run commands without a terminal attached, so owner-only commands
    refuse to run from them. A full local confirmation is not implemented yet.
    """
    return sys.stdin.isatty() and sys.stderr.isatty()


def prompt(label: str, *, confirm: bool = False) -> str:
    if not interactive():
        raise SecretStoreError("Run this command from a local interactive terminal.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            value = getpass.getpass(label)
            if confirm and value != getpass.getpass("Confirm: "):
                raise SecretStoreError("The entries did not match.")
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        raise SecretStoreError("The hidden terminal prompt was cancelled or unavailable.") from None
    return value
