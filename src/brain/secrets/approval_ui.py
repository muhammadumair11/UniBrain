"""Standalone desktop prompt. The only output is the masked credential on approval."""

import json
import sys
import tkinter as tk
from tkinter import messagebox, simpledialog


def main() -> None:
    notice = json.load(sys.stdin)
    window = tk.Tk()
    window.withdraw()
    try:
        if notice.get("confidential"):
            heading = "Uni-Brain confidential access request"
            subject = f"Vault: {notice['title']}"
            scope = (
                "Allow this session to read confidential notes for this purpose "
                f"for {notice['minutes']} minutes?"
            )
        else:
            heading = "Uni-Brain secret request"
            subject = f"Secret: {notice['title']}"
            scope = "Approve this one request?"
        approved = messagebox.askyesno(
            heading,
            f"{subject}\n"
            f"Client: {notice['actor']}\n"
            f"Stated purpose: {notice['purpose']}\n\n"
            "Approval allows the requesting client to receive private data. A cloud model "
            "sends it off this machine to its provider.\n\n" + scope,
            default=messagebox.NO,
            icon=messagebox.WARNING,
            parent=window,
        )
        password = (
            simpledialog.askstring("Uni-Brain", "Vault master password:", show="*", parent=window)
            if approved
            else None
        )
        print(json.dumps(password))
    finally:
        window.destroy()


if __name__ == "__main__":
    main()
