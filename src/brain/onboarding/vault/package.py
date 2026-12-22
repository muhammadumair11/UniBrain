"""Build the distributable zip of the UniBrain source."""

import re
import zipfile
from pathlib import Path

from brain.onboarding.vault.template import _template_files
from brain.secrets.store import SecretStoreError

PUBLIC_FILES = (
    ".gitattributes",
    ".gitignore",
    ".python-version",
    "pyproject.toml",
    "uv.lock",
    "setup.cmd",
    "Open UniBrain City.cmd",
    "src/brain/interfaces/vault_city.html",
    "setup.command",
    "README.md",
    "CONTRIBUTING.md",
    "LICENSE",
    "docs/LICENSE.md",
    "docs/ai/FOUNDATION.md",
    "docs/ai/START.md",
    "docs/guides/getting-started.md",
    "docs/guides/managing.md",
    "docs/guides/approvals-and-privacy.md",
    "docs/guides/skills.md",
    "docs/guides/ai-clients.md",
    "docs/testing.md",
    "docs/roadmap.md",
    ".github/copilot-instructions.md",
)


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
    sources += sorted(skill_root.glob("_shared/*.md"))
    sources += sorted(p for p in skill_root.glob("_templates/*/*") if p.is_file())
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
