"""Make a new vault, or add UniBrain to an existing Obsidian vault without touching its notes."""

import json
import tempfile
from pathlib import Path

from brain.kernel.blocks.paths import plain_files
from brain.kernel.io import fileio
from brain.onboarding.vault.template import FOLDERS, MANIFEST, _check, _template_files, _write_tree
from brain.secrets.store import initialize


def create(root: Path, template: Path, name: str, password: str | None) -> None:
    """Create a vault. Without a password the master key is set later, privately (setup)."""
    empty = root.is_dir() and not any(root.iterdir())
    if root.exists() and not empty:
        raise ValueError("Choose a new or empty vault folder.")
    if not name.strip():
        raise ValueError("Enter the owner's name.")
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".brain-create-", dir=root.parent) as work:
        stage = Path(work) / "vault"
        _write_tree(stage, _template_files(template))
        if password is not None:
            initialize(stage, password)
        fileio.write_new(stage, "_brain/owner.json", json.dumps({"name": name.strip()}) + "\n")
        _check(stage)
        if empty and root.is_dir() and not any(root.iterdir()):
            root.rmdir()
        if root.exists():
            raise FileExistsError(root)
        stage.rename(root)


def _additions(
    root: Path, template: Path, name: str, password: str | None, stage: Path
) -> list[tuple[str, Path]]:
    """Build the new vault in ``stage`` and list what adopting ``root`` adds; refuse conflicts."""
    if not root.is_dir() or not (root / ".obsidian").is_dir():
        raise ValueError("Choose an existing Obsidian vault folder containing .obsidian.")
    plain_files(root)  # Reject linked paths before adding any files.
    if (root / "_brain").exists():
        raise ValueError(
            "This folder already contains _brain but no valid UniBrain manifest. "
            "Restore the original manifest or choose another vault; existing files were preserved."
        )
    create(stage, template, name, password)
    additions: list[tuple[str, Path]] = []
    for source in plain_files(stage):
        relative = source.relative_to(stage).as_posix()
        target = root / relative
        if target.exists():
            if relative.startswith(".obsidian/") and target.is_file():
                continue
            raise ValueError(
                f"UniBrain needs {relative}, which already exists. "
                "Move or rename that item, then rerun setup. Existing files were preserved."
            )
        for parent in target.parents:
            if parent == root:
                break
            if parent.exists() and not parent.is_dir():
                raise ValueError(f"A file blocks the required folder {parent.name}.")
        additions.append((relative, source))
    for folder in FOLDERS:
        if (root / folder).exists() and not (root / folder).is_dir():
            raise ValueError(f"A file blocks the required folder {folder}.")
    return additions


def adopt_additions(root: Path, template: Path, name: str) -> list[str]:
    """The files adopting ``root`` would add, without changing ``root``; refuses conflicts."""
    with tempfile.TemporaryDirectory(prefix=".brain-adopt-preview-") as work:
        return sorted(rel for rel, _ in _additions(root, template, name, None, Path(work) / "v"))


def adopt(root: Path, template: Path, name: str, password: str | None) -> None:
    """Initialize an Obsidian vault without replacing existing notes or settings."""
    with tempfile.TemporaryDirectory(prefix=".brain-adopt-", dir=root.parent) as work:
        additions = _additions(root, template, name, password, Path(work) / "vault")
        # Publish the manifest last so an interrupted import is never treated as ready.
        additions.sort(key=lambda item: (item[0] == MANIFEST, item[0]))
        created: list[Path] = []
        directories: list[Path] = []

        def ensure_directory(path: Path) -> None:
            if path.is_dir():
                return
            ensure_directory(path.parent)
            path.mkdir()
            directories.append(path)

        try:
            for folder in FOLDERS:
                ensure_directory(root / folder)
            for relative, source in additions:
                target = root / relative
                ensure_directory(target.parent)
                with target.open("xb") as output:
                    created.append(target)
                    output.write(source.read_bytes())
        except OSError:
            for path in reversed(created):
                path.unlink()
            for path in reversed(directories):
                path.rmdir()
            raise
