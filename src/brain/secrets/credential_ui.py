"""Private credential entry in a small window, so passwords never pass through chat.

Run as a separate process: the notice arrives as JSON on standard input, and the answer (or
null when cancelled) is printed as JSON. ``mode: "new"`` asks twice for a new master password;
``mode: "secret"`` asks for a backup password, a vault's master password or a credential, with
wording fixed here per ``kind``; ``mode: "confirm"`` shows the engine's summary of an
irreversible step with Confirm / Cancel (Cancel is the default); otherwise it asks once to unlock
data the owner already approved in chat. Only the engine writes the notice: paths it shows are
labelled as data, and the AI client cannot click or type in this window.
"""

import json
import sys
import tkinter as tk
from tkinter import messagebox, simpledialog
from typing import Any


def _new(notice: dict[str, Any], window: tk.Tk) -> str | None:
    title = "UniBrain - set your master password"
    text = (
        f"Vault: {notice['vault']}\n\nChoose the master password for this vault. "
        "It cannot be recovered; never paste it into chat."
    )
    while True:
        first = simpledialog.askstring(title, text, show="*", parent=window)
        if first is None:
            return None
        second = simpledialog.askstring(title, "Type it again to confirm:", show="*", parent=window)
        if second is None:
            return None
        if first and first == second:
            return first
        messagebox.showerror(title, "The entries were empty or did not match. Try again.")


# kind: (title, text before the subject, subject label, asks twice)
SECRETS = {
    "backup-new": (
        "UniBrain - backup password",
        "Choose a password for this encrypted backup.",
        "File",
        True,
    ),
    "backup-open": (
        "UniBrain - open a backup",
        "Enter the password of this backup.",
        "File",
        False,
    ),
    "vault-open": (
        "UniBrain - switch vault",
        "Enter this vault's master password to switch to it.",
        "Vault",
        False,
    ),
    "credential": (
        "UniBrain - store a credential",
        "Enter the value to store encrypted.",
        "Name",
        True,
    ),
    "master-unlock": (
        "UniBrain - unlock the vault",
        "Enter this vault's master password to store the credential.",
        "Vault",
        False,
    ),
}
NOTE = "You decided this in chat. Never paste it into chat; it cannot be recovered."


def _secret(notice: dict[str, Any], window: tk.Tk) -> str | None:
    title, text, label, twice = SECRETS[notice["kind"]]
    shown = f"{text}\n\n{label}: {notice['subject']}\n\n{NOTE}"
    first = simpledialog.askstring(title, shown, show="*", parent=window)
    if not first or not twice:
        return first or None
    second = simpledialog.askstring(title, "Type it again to confirm:", show="*", parent=window)
    if second != first:
        messagebox.showerror(title, "The entries did not match. Nothing was changed.")
        return None
    return first


def _confirm(notice: dict[str, Any], window: tk.Tk) -> str | None:
    lines = "\n".join(f"- {line}" for line in notice["lines"])
    text = (
        f"{notice['operation']}\n\n{lines}\n\nThis cannot be undone. Only you can confirm "
        "it here; your AI client cannot. Confirm?"
    )
    agreed = messagebox.askyesno(
        "UniBrain - confirm", text, icon="warning", default="no", parent=window
    )
    return "confirmed" if agreed else None


def main() -> None:
    notice = json.load(sys.stdin)
    window = tk.Tk()
    window.withdraw()
    try:
        if notice.get("mode") == "new":
            password = _new(notice, window)
        elif notice.get("mode") == "secret":
            password = _secret(notice, window)
        elif notice.get("mode") == "confirm":
            password = _confirm(notice, window)
        else:
            password = simpledialog.askstring(
                "UniBrain - unlock encrypted data",
                f"{notice['title']}\nPurpose: {notice['purpose']}\n\n"
                "You confirmed this access in chat. Enter the vault master password privately:",
                show="*",
                parent=window,
            )
        print(json.dumps(password))
    finally:
        window.destroy()


if __name__ == "__main__":
    main()
