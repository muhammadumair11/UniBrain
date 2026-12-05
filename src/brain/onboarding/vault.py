"""Build a clean vault, package a template, and reset with an optional verified backup."""

import base64
import datetime as dt
import hashlib
import io
import json
import re
import secrets
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from cryptography.exceptions import InvalidTag

from brain.core import fileio, templates
from brain.core.catalog import MANAGED_INSTRUCTIONS, MANAGED_MARKER
from brain.core.types import Registry
from brain.onboarding.recipe import guide
from brain.read.check import check
from brain.secrets.store import SecretStoreError, _b64, _derive, _open, _seal, initialize

MANIFEST = "_brain/manifest.json"
BACKUP_AAD = b"brain/vault-backup/v1"
FOLDERS = (
    "00 Inbox",
    "01 Me",
    "02 People",
    "03 Organizations",
    "04 Projects",
    "05 Areas",
    "06 Notes",
    "07 Sources",
    "08 Journal",
    "09 Tasks",
    "10 Vault",
    "11 Reasoning",
    "12 Agency",
    "Attachments",
    "13 Opportunities",
)
TEMPLATE_ROOT = Path(__file__).resolve().parents[3] / "template"
PUBLIC_FILES = (
    ".gitattributes",
    ".gitignore",
    ".python-version",
    "pyproject.toml",
    "uv.lock",
    "setup.cmd",
    "setup.command",
    "README.md",
    "CONTRIBUTING.md",
    "LICENSE",
    "docs/INSTALL.md",
    "docs/MANAGEMENT.md",
    "docs/APPROVALS.md",
    "docs/LICENSE.md",
    "docs/ai/FOUNDATION.md",
    "docs/ai/START.md",
    ".github/copilot-instructions.md",
    "docs/simple/README.md",
    "docs/tracing.md",
)


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _plain_files(root: Path) -> list[Path]:
    entries = sorted(root.rglob("*"))
    for entry in entries:
        if entry.is_symlink() or (hasattr(entry, "is_junction") and entry.is_junction()):
            raise ValueError("The vault contains a linked path. Move it aside before continuing.")
    return [item for item in entries if item.is_file()]


def _template_files(template: Path) -> dict[str, bytes]:
    """Package the shipped configuration allowlist and generate generic content."""
    registry = Registry.load(template / "_brain/types")
    files = {
        f"_brain/types/{name}": (template / "_brain/types" / name).read_bytes()
        for name in sorted(item.source_file for item in registry.types.values())
    }
    for path in (
        "_brain/attention.yaml",
        "_brain/delegation.yaml",
        "_brain/rules/weights.yaml",
        "_brain/autonomy.yaml",
        "_brain/permissions.yaml",
    ):
        files[path] = (template / path).read_bytes()
    files.update(
        {
            f"_brain/templates/{name}.md": templates.markdown_template(registry[name]).encode()
            for name in registry.names()
        }
    )
    files["_brain/onboarding/recipe.md"] = guide().encode()
    foundation = template.parent / "docs/ai/FOUNDATION.md"
    if foundation.is_file():
        files["_brain/ai/FOUNDATION.md"] = foundation.read_bytes()
    files["_brain/constitution-starter.md"] = templates.markdown_template(
        registry["constitution"]
    ).encode()
    files[".obsidian/core-plugins.json"] = b'{"bases":true,"file-explorer":true,"templates":true}\n'
    files[".obsidian/community-plugins.json"] = b"[]\n"
    files[".obsidian/templates.json"] = b'{"folder":"_brain/templates"}\n'
    files["_brain/plugin-licenses.json"] = b'{"bundled":[],"uses_core":["Bases","Templates"]}\n'
    files["Home.md"] = (
        "# Home\n\n[[\u005fbrain/onboarding/recipe|Getting started]]\n\n"
        "## Open tasks\n\n![[Open tasks.base]]\n\n## Active projects\n\n![[Active projects.base]]\n"
    ).encode()
    for title, kind, status in (
        ("Open tasks", "task", "todo"),
        ("Active projects", "project", "active"),
    ):
        condition = (
            f'note.status == "{status}"'
            if kind == "project"
            else '(note.status == "todo" || note.status == "doing")'
        )
        files[f"{title}.base"] = (
            f"filters:\n  and:\n    - 'note.type == \"{kind}\"'\n    - '{condition}'\n"
            f"views:\n  - type: table\n    name: {title}\n    order: [file.name, note.status]\n"
        ).encode()
    instructions = (
        MANAGED_MARKER + "\n# Working in this Uni-Brain vault\n\n"
        "Use Uni-Brain commands for reads and writes. Call session_start first "
        "and session_end when done. Invoke the router with `--unibrain`.\n"
        "Call onboarding first. Obsidian and onboarding are mandatory before normal operations. "
        "Explain setup-required responses and guide the next step until status is ready. "
        "Use onboarding_submit and onboarding_edit only for setup answers. "
        "Never bypass the gate with direct file writes, alternate vaults or fabricated answers.\n"
    )
    if "_brain/ai/FOUNDATION.md" in files:
        instructions += (
            "See [_brain/ai/FOUNDATION.md](_brain/ai/FOUNDATION.md) for the command contract.\n"
        )
    files.update({name: instructions.encode() for name in MANAGED_INSTRUCTIONS})
    return files


def _write_tree(root: Path, files: dict[str, bytes], *, with_manifest: bool = True) -> None:
    for folder in FOLDERS:
        (root / folder).mkdir(parents=True, exist_ok=True)
    for name, payload in files.items():
        path = root / PurePosixPath(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    if with_manifest:
        manifest = {
            "version": 1,
            "folders": list(FOLDERS),
            "files": {name: _hash(payload) for name, payload in files.items()},
        }
        fileio.write_new(root, MANIFEST, json.dumps(manifest, indent=2, sort_keys=True) + "\n")


def _check(root: Path) -> None:
    report = check(root, Registry.load(root / "_brain/types"))
    # Home is a dashboard. All data records must otherwise pass the regular check.
    errors = report.errors
    if errors:
        raise ValueError(f"Generated vault failed validation: {errors[0].path}.")


def create(root: Path, template: Path, name: str, password: str) -> None:
    empty = root.is_dir() and not any(root.iterdir())
    if root.exists() and not empty:
        raise ValueError("Choose a new or empty vault folder.")
    if not name.strip():
        raise ValueError("Enter the owner's name.")
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".brain-create-", dir=root.parent) as work:
        stage = Path(work) / "vault"
        _write_tree(stage, _template_files(template))
        initialize(stage, password)
        fileio.write_new(stage, "_brain/owner.json", json.dumps({"name": name.strip()}) + "\n")
        _check(stage)
        if empty and root.is_dir() and not any(root.iterdir()):
            root.rmdir()
        if root.exists():
            raise FileExistsError(root)
        stage.rename(root)


def adopt(root: Path, template: Path, name: str, password: str) -> None:
    """Initialize an Obsidian vault without replacing existing notes or settings."""
    if not root.is_dir() or not (root / ".obsidian").is_dir():
        raise ValueError("Choose an existing Obsidian vault folder containing .obsidian.")
    _plain_files(root)  # Reject linked paths before adding any files.
    if (root / "_brain").exists():
        raise ValueError(
            "This folder already contains _brain but no valid UniBrain manifest. "
            "Restore the original manifest or choose another vault; existing files were preserved."
        )
    with tempfile.TemporaryDirectory(prefix=".brain-adopt-", dir=root.parent) as work:
        stage = Path(work) / "vault"
        create(stage, template, name, password)
        additions: list[tuple[str, Path]] = []
        for source in _plain_files(stage):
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


def reset_plan(root: Path, template: Path) -> tuple[dict[str, bytes], dict[str, Any]]:
    raw = fileio.read_text(root, MANIFEST)
    if raw is None:
        raise ValueError("Reset requires a Uni-Brain vault with a template manifest.")
    original = json.loads(raw)
    files = _template_files(template)
    hashes = {name: _hash(payload) for name, payload in files.items()}
    if (
        not isinstance(original, dict)
        or original.get("version") != 1
        or not isinstance(original.get("files"), dict)
        or not original["files"]
        or any(
            not isinstance(name, str)
            or not isinstance(value, str)
            or re.fullmatch(r"[0-9a-f]{64}", value) is None
            for name, value in original["files"].items()
        )
    ):
        raise ValueError("Reset requires a valid UniBrain version-1 template manifest.")
    if root.is_symlink() or (hasattr(root, "is_junction") and root.is_junction()):
        raise ValueError("Reset requires the actual vault folder, not a linked path.")
    inventory = {
        path.relative_to(root).as_posix(): _hash(path.read_bytes()) for path in _plain_files(root)
    }
    return files, {
        "vault": str(root.resolve()),
        "remove": sorted(inventory.keys() - files.keys() - {MANIFEST}),
        "restore": sorted(name for name, value in hashes.items() if inventory.get(name) != value),
        "inventory": inventory,
    }


def backup(root: Path, path: Path, password: str) -> None:
    if not password or path.resolve().is_relative_to(root.resolve()) or path.exists():
        raise ValueError("Choose a new backup file outside the vault and a nonempty password.")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for source in _plain_files(root):
            archive.write(source, source.relative_to(root).as_posix())
    salt = secrets.token_bytes(16)
    key = _derive(password, salt)
    packet = {"version": 1, "salt": _b64(salt), **_seal(key, buffer.getvalue(), BACKUP_AAD)}
    content = json.dumps(packet) + "\n"
    fileio.write_new(path.parent, path.name, content)
    try:
        with _backup_archive(path, password) as archive:
            if archive.testzip() is not None:
                raise ValueError("The encrypted backup failed verification.")
    except Exception:
        path.unlink()
        raise


def _backup_archive(path: Path, password: str) -> zipfile.ZipFile:
    try:
        packet = json.loads(path.read_text(encoding="utf-8"))
        salt = base64.b64decode(packet["salt"], validate=True)
        if packet["version"] != 1 or len(salt) != 16:
            raise ValueError("invalid backup format")
        key = _derive(password, salt)
        return zipfile.ZipFile(io.BytesIO(_open(key, packet, BACKUP_AAD)))
    except (KeyError, TypeError, ValueError, InvalidTag, zipfile.BadZipFile) as exc:
        raise SecretStoreError("The backup could not be opened with that password.") from exc


def restore_backup(path: Path, target: Path, password: str) -> None:
    if target.exists():
        raise ValueError("Choose a new destination for the restored vault.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with (
        _backup_archive(path, password) as archive,
        tempfile.TemporaryDirectory(prefix=".brain-restore-", dir=target.parent) as work,
    ):
        stage = Path(work) / "restored"
        stage.mkdir()
        for info in archive.infolist():
            name = PurePosixPath(info.filename)
            if (
                name.is_absolute()
                or not name.parts
                or any(
                    part in {"..", "."} or ":" in part or "\\" in part or part.rstrip(" .") != part
                    for part in name.parts
                )
                or info.is_dir()
            ):
                raise ValueError("The backup contains an invalid entry path.")
            file = stage / name
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("xb") as handle, archive.open(info) as entry:
                shutil.copyfileobj(entry, handle)
        if target.exists():
            raise FileExistsError(target)
        stage.rename(target)


def reset(root: Path, template: Path, expected: dict[str, str]) -> None:
    files, plan = reset_plan(root, template)
    if plan["inventory"] != expected:
        raise ValueError("The vault changed after preview. Review the new reset list.")
    work = Path(tempfile.mkdtemp(prefix=".brain-reset-", dir=root.parent))
    stage, previous = work / "fresh", work / "previous"
    try:
        _write_tree(stage, files)
        _check(stage)
        if reset_plan(root, template)[1]["inventory"] != expected:
            raise ValueError("The vault changed while staging reset.")
        root.rename(previous)
        try:
            stage.rename(root)
        except OSError:
            previous.rename(root)
            raise
        shutil.rmtree(previous)
    finally:
        if not previous.exists():
            shutil.rmtree(work)


def build_zip(repository: Path, output: Path) -> int:
    """Ship only source, generic template inputs and bootstrap files."""
    sources = [repository / name for name in PUBLIC_FILES]
    sources += sorted((repository / "src/brain").rglob("*.py"))
    sources += sorted((repository / "src/brain").rglob("*.yaml"))
    sources += sorted((repository / "src/brain/interfaces").glob("vault_atlas.html"))
    sources += sorted((repository / "src/brain/interfaces").glob("*.tcss"))
    sources += sorted((repository / "src/brain/interfaces").glob("*.css"))
    skill_root = repository / "template/_brain/skills"
    sources += sorted(
        path
        for path in skill_root.glob("*/*")
        if path.name in {"SKILL.md", "unibrain.yaml", "examples.yaml"}
    )
    sources += sorted(skill_root.glob("*/references/*.md"))
    sources += [
        repository / "template" / path
        for path in _template_files(repository / "template")
        if (repository / "template" / path).is_file()
    ]
    if output.exists() or not sources:
        raise ValueError("Choose a new path for the zip.")
    suspicious = re.compile(
        rb"-----BEGIN [A-Z0-9 ]{0,30}PRIVATE KEY-----\r?\n|(?:sk-ant-|ghp_|AKIA)[A-Za-z0-9]{15,}"
    )
    payloads = {}
    for source in sources:
        if (
            not source.resolve(strict=True).is_relative_to(repository.resolve())
            or source.is_symlink()
        ):
            raise ValueError("Distribution paths must be regular files inside the source tree.")
        payload = source.read_bytes()
        if suspicious.search(payload):
            raise SecretStoreError(f"Credential-like content found in {source.name}.")
        payloads[source.relative_to(repository).as_posix()] = payload
    payloads["template/_brain/plugin-licenses.json"] = _template_files(repository / "template")[
        "_brain/plugin-licenses.json"
    ]
    with zipfile.ZipFile(output, "x", zipfile.ZIP_DEFLATED) as archive:
        for name, value in sorted(payloads.items()):
            entry = zipfile.ZipInfo(name)
            if name == "setup.command":
                entry.create_system, entry.external_attr = 3, 0o100755 << 16
            archive.writestr(entry, value, compress_type=zipfile.ZIP_DEFLATED)
    return len(payloads)


def default_backup(root: Path) -> Path:
    return root.parent / f"{root.name}-{dt.datetime.now():%Y%m%d-%H%M%S}.brain-backup"
