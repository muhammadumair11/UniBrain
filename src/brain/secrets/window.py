"""Open the private credential window and return what the owner typed, or None if cancelled.

The window runs as its own process (``credential_ui.py``), so the password goes from the owner's
keyboard to this engine process only; the AI client never sees it.
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from brain.secrets.store import SecretStoreError

SCRIPT = Path(__file__).with_name("credential_ui.py")


def ask(notice: dict[str, Any], *, timeout: float) -> str | None:
    try:
        result = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)],
            input=json.dumps(notice),
            encoding="utf-8",
            capture_output=True,
            check=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        value = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise SecretStoreError(
            "The private credential window was unavailable or timed out."
        ) from None
    if value is not None and not isinstance(value, str):
        raise SecretStoreError("The private credential window returned an invalid response.")
    return value
