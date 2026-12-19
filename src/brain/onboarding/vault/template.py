"""The vault template: its folders and files, writing a tree, and checking a vault."""

import json
from pathlib import Path, PurePosixPath

from brain.kernel.blocks.digest import sha256_bytes
from brain.kernel.io import fileio
from brain.kernel.notes.catalog import MANAGED_INSTRUCTIONS, MANAGED_MARKER
from brain.kernel.types import Registry, templates
from brain.onboarding.recipe import guide
from brain.read.check import check

MANIFEST = "_brain/manifest.json"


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


TEMPLATE_ROOT = Path(__file__).resolve().parents[4] / "template"


def _hash(data: bytes) -> str:
    return sha256_bytes(data)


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
        "_brain/meaning.yaml",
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
        MANAGED_MARKER + "\n# Working in this UniBrain vault\n\n"
        "Use UniBrain commands for reads and writes. Call session_start first "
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
    report = check(root, Registry.load(root / "_brain/types"), index_fresh=False)  # no command
    # Home is a dashboard. All data records must otherwise pass the regular check.
    errors = report.errors
    if errors:
        raise ValueError(f"Generated vault failed validation: {errors[0].path}.")
