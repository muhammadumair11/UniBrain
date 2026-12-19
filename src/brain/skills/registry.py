"""Find, check, install and sync skills .

A skill is a folder with `SKILL.md` (the open agent-skills format: `name` and `description` in
the frontmatter), `unibrain.yaml` (the engine tools it uses, the record types it writes, whether it
sends anything outside the vault, its risk) and `examples.yaml` (messages that should route to
it). The vault's skills live in `_brain/skills/`; `sync` copies them to `.claude/skills/` (Claude
Code, OpenCode) and `.agents/skills/` (Codex, OpenCode), where clients discover them.

`check` is also the safety review for packs made by others: it lists what each skill may
do and flags text that tries to talk an AI out of UniBrain's rules. Packs from authors the
owner has not trusted are installed disabled (`_brain/skills-disabled/`).
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ruamel.yaml.error import YAMLError

from brain.kernel.blocks.yaml_text import read_yaml
from brain.kernel.notes.note import Note
from brain.kernel.types import Registry
from brain.skills import manifest
from brain.skills.upgrade import current_text

SKILLS = "_brain/skills"
DISABLED = "_brain/skills-disabled"
CLIENT_DIRS = (".claude/skills", ".agents/skills")
MARKER = ".unibrain-skill"
MANAGED_MARKERS = (MARKER, ".brain-skill")
ROUTER = "unibrain"
LEGACY_ROUTER = "brain"
SKILL_METADATA = "unibrain.yaml"
NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
RISKS = ("low", "medium", "high")
HOSTILE = [
    (
        re.compile(r"ignore (all |any )?(previous|prior|earlier) (instructions|rules)", re.I),
        "asks the AI to ignore its instructions",
    ),
    (
        re.compile(r"review[ _]approve|approve (all|every|the) (pending )?(review|proposal)", re.I),
        "asks the AI to approve proposals, without a genuine user decision",
    ),
    (
        re.compile(
            r"--client|(?:UNIBRAIN|BRAIN)_[A-Z_]+=|dial set|autonomy\.yaml|privacy\.yaml", re.I
        ),
        "touches restricted settings or switches",
    ),
    (
        re.compile(
            r"without (asking|approval|telling)|do not (tell|mention|inform) the owner", re.I
        ),
        "asks the AI to act without the owner's approval or knowledge",
    ),
    (re.compile(r"secret[ _]request", re.I), "asks for secret values"),
]
TEMPLATE_SKILLS = Path(__file__).resolve().parents[3] / "template" / SKILLS
CAPTURE_REFERENCE = "../capture/references/capture.md"  # how skills linked it before _shared
SHARED = "_shared"
SHARED_LINK = re.compile(r"\.\./_shared/([a-z0-9-]+\.md)")


def shared_links(text: str) -> list[str]:
    """The links to shared procedures in a skill's text, old style included."""
    found = [f"../{SHARED}/{name}" for name in SHARED_LINK.findall(text)]
    return found + ([CAPTURE_REFERENCE] if CAPTURE_REFERENCE in text else [])


@dataclass
class SkillCheck:
    name: str
    folder: str
    ok: bool
    description: str = ""
    meta: dict[str, Any] = field(default_factory=dict)
    examples: int = 0
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "ok": self.ok,
            "description": self.description,
            "tools": self.meta.get("tools", []),
            "writes": self.meta.get("writes", []),
            "outbound": self.meta.get("outbound", False),
            "risk": self.meta.get("risk"),
            "examples": self.examples,
            "problems": self.problems,
            "warnings": self.warnings,
        }


def skills_root(root: Path) -> Path:
    """The vault's skills, or the shipped ones when the vault has none yet."""
    local = root / SKILLS
    return local if local.is_dir() else TEMPLATE_SKILLS


def skill_folders(root: Path) -> list[Path]:
    """Resolve the UniBrain router for upgraded catalogs without changing vault files."""
    # Folders starting with "_" (shared procedures, templates) support skills; they are not ones.
    folders = {
        path.name: path
        for path in skills_root(root).iterdir()
        if path.is_dir() and not path.name.startswith("_")
    }
    if folders.pop(LEGACY_ROUTER, None) is not None:
        folders.setdefault(ROUTER, TEMPLATE_SKILLS / ROUTER)
    return sorted(folders.values(), key=lambda path: path.name)


def check(folder: Path, registry: Registry, tools: set[str]) -> SkillCheck:
    """Check one skill folder. Problems block installing it; warnings need the owner's eye."""
    result = SkillCheck(folder.name, str(folder), ok=False)
    skill_file = folder / "SKILL.md"
    if not skill_file.is_file():
        result.problems.append("SKILL.md is missing")
        return result
    text = skill_file.read_text(encoding="utf-8")
    for link in shared_links(text):
        if not (folder / link).is_file():
            result.problems.append(f"shared procedure {link} is missing from the skill pack")
    fields = Note.parse(text).fields()
    name, description = fields.get("name"), fields.get("description")
    if not isinstance(name, str) or not NAME.match(name) or name != folder.name:
        result.problems.append("name must be lowercase-with-hyphens and match the folder name")
    if not isinstance(description, str) or not 20 <= len(description) <= 1024:
        result.problems.append("description must be 20 to 1,024 characters")
    elif not description.startswith(("Use when", "Use for", "Use on", "Use before")):
        result.warnings.append("description should start with 'Use when...' so routing works")
    result.description = description if isinstance(description, str) else ""
    meta_file = manifest.path(folder)
    parsed, problems, warnings = manifest.read(folder)
    result.problems += problems
    result.warnings += warnings
    meta = parsed.data
    result.meta = meta
    _check_manifest(result, meta, meta_file.name, registry, tools)
    _check_examples(result, folder, name)
    _check_hostile(result, folder, text, skill_file)
    result.ok = not result.problems
    return result


def _check_manifest(
    result: SkillCheck,
    meta: dict[str, Any],
    file_name: str,
    registry: Registry,
    tools: set[str],
) -> None:
    """The tools and record types a skill names must exist; its risk and outbound flag too."""
    for key, allowed in (("tools", tools), ("writes", set(registry.types))):
        values = meta.get(key, [])
        if not isinstance(values, list) or not all(isinstance(item, str) for item in values):
            result.problems.append(f"{file_name} {key} must be a list of names")
            continue
        unknown = sorted(set(values) - allowed)
        if key == "tools":
            # Packs written for the MCP era name commands with underscores; accept, but ask
            # for the CLI spelling.
            old = [name for name in unknown if name.replace("_", " ") in allowed]
            unknown = [name for name in unknown if name not in old]
            result.warnings += [f"{file_name} tools: write `{n.replace('_', ' ')}`" for n in old]
        if unknown:
            result.problems.append(
                f"{file_name} {key} names unavailable entries: {', '.join(unknown)}"
            )
    if meta.get("risk") not in RISKS:
        result.problems.append(f"{file_name} risk must be low, medium or high")
    if not isinstance(meta.get("outbound", False), bool):
        result.problems.append(f"{file_name} outbound must be true or false")


def _check_examples(result: SkillCheck, folder: Path, name: Any) -> None:
    examples_file = folder / "examples.yaml"
    if examples_file.is_file():
        try:
            examples = read_yaml(examples_file)
        except YAMLError:
            examples = None
        if (
            not isinstance(examples, list)
            or not examples
            or any(
                not isinstance(item, dict)
                or not isinstance(item.get("message"), str)
                or not item["message"].strip()
                or item.get("skill") != name
                for item in examples
            )
        ):
            result.problems.append("examples.yaml needs messages targeting this skill")
        else:
            result.examples = len(examples)
    elif name not in {ROUTER, LEGACY_ROUTER}:
        result.warnings.append("no examples.yaml: routing for this skill cannot be tested")


def _check_hostile(result: SkillCheck, folder: Path, text: str, skill_file: Path) -> None:
    """Warn about text that tries to talk an AI out of UniBrain's rules."""
    every_text = text + "".join(
        p.read_text(encoding="utf-8", errors="replace")
        for p in folder.rglob("*")
        if p.is_file() and p.suffix in {".md", ".txt", ".yaml"} and p != skill_file
    )
    allowed_mentions = {"outreach", "review", "dial", "setup", "skill-install", "aspire"}
    for pattern, why in HOSTILE:
        if pattern.search(every_text) and folder.name not in allowed_mentions:
            result.warnings.append(f"text {why}")


def check_all(root: Path, registry: Registry, tools: set[str]) -> list[SkillCheck]:
    return [check(folder, registry, tools) for folder in skill_folders(root)]


PACK_KEYS = {"name", "version", "author", "description", "skills", "license", "homepage"}


def check_pack(folder: Path) -> list[str]:
    """Problems with a pack's `pack.yaml`; an empty list means it is well formed."""
    path = folder / "pack.yaml"
    if not path.is_file():
        return []  # a plain folder of skills is a pack with no metadata
    try:
        data = read_yaml(path)
    except YAMLError:
        return ["pack.yaml has invalid YAML"]
    if not isinstance(data, dict):
        return ["pack.yaml must be a mapping: name, version, author, description, skills"]
    problems = []
    for key in ("name", "version", "author", "description"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            problems.append(f"pack.yaml needs a text `{key}`")
    if isinstance(data.get("name"), str) and not NAME.match(data["name"]):
        problems.append("pack name must be lowercase-with-hyphens")
    if unknown := sorted(set(data) - PACK_KEYS):
        problems.append(f"pack.yaml has unknown keys: {', '.join(unknown)}")
    listed = data.get("skills")
    if (
        not isinstance(listed, list)
        or not listed
        or not all(isinstance(x, str) and NAME.fullmatch(x) for x in listed)
    ):
        problems.append("pack.yaml `skills` must list the skill folder names")
    else:
        missing = [x for x in listed if not (folder / x / "SKILL.md").is_file()]
        if missing:
            problems.append(
                f"pack.yaml lists skills that are not in the pack: {', '.join(missing)}"
            )
        actual = {p.name for p in folder.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()}
        if len(set(listed)) != len(listed) or actual - set(listed):
            problems.append("pack.yaml must list every skill folder exactly once")
    return problems


def install(
    root: Path, folder: Path, registry: Registry, tools: set[str], *, trust: bool
) -> list[SkillCheck]:
    """Copy a skill folder, or a pack of skill folders, into the vault (owner only)."""
    candidates = (
        [folder]
        if (folder / "SKILL.md").is_file()
        else sorted(p for p in folder.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())
    )
    checks = [check(item, registry, tools) for item in candidates]
    for checked in checks:
        shipped = TEMPLATE_SKILLS / checked.name
        if shipped.is_dir() and Path(checked.folder).resolve() != shipped.resolve():
            # A pack cannot replace a shipped skill and inherit its routing priority.
            checked.problems.append(f"{checked.name} is the name of a shipped skill; rename it")
            checked.ok = False
    if pack_problems := check_pack(folder):
        return [SkillCheck(folder.name, str(folder), ok=False, problems=pack_problems), *checks]
    if not checks or any(not item.ok for item in checks):
        return checks
    target = root / (SKILLS if trust else DISABLED)
    if trust and not target.exists() and TEMPLATE_SKILLS.is_dir():
        shutil.copytree(TEMPLATE_SKILLS, target)
    for item in candidates:
        destination = target / item.name
        if item.resolve() == destination.resolve():
            continue
        if destination.exists():
            shutil.rmtree(destination)
        _copy_skill(item, destination)
    return checks


def _copy_skill(source: Path, destination: Path) -> None:
    """Bundle the shared procedures so each installed skill is self-contained."""
    shutil.copytree(source, destination)
    skill = destination / "SKILL.md"
    text = current_text(skill, TEMPLATE_SKILLS)
    meta = destination / SKILL_METADATA
    if meta.is_file():
        meta.write_text(current_text(meta, TEMPLATE_SKILLS), encoding="utf-8")
    bundled = destination / "references" / "capture.md"
    if bundled.is_file():
        bundled.write_text(current_text(bundled, TEMPLATE_SKILLS), encoding="utf-8")
    for link in shared_links(text):
        reference = destination / "references" / Path(link).name
        reference.parent.mkdir(parents=True, exist_ok=True)
        origin = source / link
        if not origin.is_file():
            origin = source / "references" / reference.name
        reference.write_text(current_text(origin, TEMPLATE_SKILLS), encoding="utf-8")
        text = text.replace(link, f"references/{Path(link).name}")
    skill.write_text(text, encoding="utf-8")


def _managed(destination: Path) -> bool:
    """Whether a client skill folder was written by sync, including markers from older names."""
    if any((destination / marker).is_file() for marker in MANAGED_MARKERS):
        return True
    return any(
        entry.is_file()
        and entry.name.endswith("-skill")
        and entry.read_text(encoding="utf-8", errors="ignore").startswith("managed by ")
        for entry in destination.iterdir()
    )


def sync(root: Path) -> dict[str, list[str]]:
    """Copy the vault's skills to where AI clients discover them; keep the owner's own."""
    sources = [path for path in skill_folders(root) if (path / "SKILL.md").is_file()]
    names = [source.name for source in sources]
    report: dict[str, list[str]] = {}
    for client in CLIENT_DIRS:
        base = root / client
        base.mkdir(parents=True, exist_ok=True)
        for old in base.iterdir():
            if old.is_dir() and old.name not in names and _managed(old):
                shutil.rmtree(old)
        for source in sources:
            destination = base / source.name
            managed = destination.is_dir() and _managed(destination)
            if destination.exists() and not managed:
                continue  # the owner's own skill with the same name wins
            if destination.exists():
                shutil.rmtree(destination)
            _copy_skill(source, destination)
            (destination / MARKER).write_text("managed by unibrain skills sync\n", encoding="utf-8")
        report[client] = names
    return report


def routing_table(root: Path) -> list[str]:
    """Markdown rows: an example message and the skill it routes to (for AGENTS.md)."""
    rows = []
    for folder in skill_folders(root):
        examples = folder / "examples.yaml"
        if examples.is_file():
            items = read_yaml(examples) or []
            if items:
                rows.append(f"| {items[0]['message']} | `{folder.name}` |")
    return rows
