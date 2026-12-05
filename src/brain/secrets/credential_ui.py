"""Private credential entry after approval has already happened in chat."""

import json
import sys
import tkinter as tk
from tkinter import simpledialog


def main() -> None:
    notice = json.load(sys.stdin)
    window = tk.Tk()
    window.withdraw()
    try:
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
