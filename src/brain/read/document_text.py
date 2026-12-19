"""Cancelable extraction in a separate process with bounded response size."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import psutil  # type: ignore[import-untyped]  # no stubs in the project lock file

from brain.kernel.assets import scratch_prefix


def _wait(process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 20
    try:
        monitored = psutil.Process(process.pid)
    except psutil.Error:
        process.kill()
        process.wait()
        raise subprocess.SubprocessError("The extraction worker could not be monitored.") from None
    while process.poll() is None:
        try:
            if time.monotonic() >= deadline or monitored.memory_info().rss > 512 * 1024 * 1024:
                process.kill()
                process.wait()
                raise subprocess.SubprocessError("Extraction exceeded its resource budget.")
            process.wait(timeout=0.1)
        except subprocess.TimeoutExpired:
            continue
        except psutil.NoSuchProcess:
            break
        except psutil.Error:
            process.kill()
            process.wait()
            raise subprocess.SubprocessError(
                "The extraction worker could not be monitored."
            ) from None
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, process.args)


def extract(path: Path, original_name: str, root: Path) -> dict[str, Any]:
    """Never parse optional document formats on a server request's own thread."""
    with tempfile.TemporaryDirectory(prefix=scratch_prefix(root, "extract")) as work:
        target = Path(work) / "text.json"
        try:
            with subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "brain.read.document_extract",
                    str(path),
                    original_name,
                    str(target),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ) as process:
                _wait(process)
            if target.stat().st_size > 12_000_000:
                raise ValueError("Extraction output exceeds its response limit.")
            result: dict[str, Any] = json.loads(target.read_text(encoding="utf-8"))
            return result
        except (subprocess.SubprocessError, OSError, ValueError):
            return {
                "status": "failed",
                "units": [],
                "warnings": ["Extraction failed or timed out; original retained."],
            }
