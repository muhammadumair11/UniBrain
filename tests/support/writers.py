"""A writer process for the concurrency invariant (importable, so it can be spawned)."""

from pathlib import Path


def append_lines(root: str, name: str, count: int) -> int:
    """Append ``count`` lines to n.md, each through a checked change; retry on conflict."""
    from brain.history.changelog import ConflictError, FileChange, apply_changes
    from brain.kernel.io import fileio

    retries = 0
    for number in range(count):
        while True:
            current = fileio.read_text(Path(root), "n.md")
            try:
                apply_changes(
                    Path(root),
                    op="append",
                    by=f"ai:{name}",
                    files=[FileChange("n.md", current, f"{current}{name}-{number}\n")],
                    consent=None,
                )
                break
            except ConflictError:
                retries += 1
    return retries
