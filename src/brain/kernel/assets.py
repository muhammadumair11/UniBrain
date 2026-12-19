"""Document asset metadata, safe filenames and content-based format detection."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from brain.kernel.blocks.digest import sha256_text
from brain.kernel.io.binary import DEFAULT_LIMIT


def scratch_prefix(root: Path, kind: str) -> str:
    """Scope temporary asset data and cleanup to exactly one vault."""
    return f"unibrain-{kind}-{sha256_text(str(root.resolve()))[:20]}-"


MEDIA = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".zip": "application/zip",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".tex": "text/x-tex",
    ".cls": "text/x-tex",
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
}
TEXT_EXTENSIONS = frozenset({".txt", ".md", ".tex", ".cls", ".csv", ".tsv"})


class ImportSpec(BaseModel):
    """Validated registration choices, separate from engine-generated asset metadata."""

    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=140)
    kind: Literal[
        "cv",
        "cover-letter",
        "report",
        "other",
        "template",
        "certificate",
        "transcript",
        "reference",
        "application-pack",
        "statement",
    ] = "other"
    edition: str = Field(default="original", min_length=1, max_length=100)
    family: str = Field(default="", max_length=100)
    variant: str = Field(default="", max_length=100)
    sensitivity: Literal["public", "personal", "confidential"] = "personal"
    summary: str = ""
    previous: str | None = None
    opportunity: str | None = None
    max_bytes: int = Field(default=DEFAULT_LIMIT, ge=1, le=DEFAULT_LIMIT)


class Asset(BaseModel):
    """Versioned metadata kept inside its referring document's privacy boundary."""

    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    size: int = Field(ge=0)
    filename: str
    media_type: str
    family: str = ""
    variant: str = ""
    preferred: bool = False
    encrypted: bool = False
    plaintext_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    plaintext_size: int | None = Field(default=None, ge=0)


def filename(name: str, *, note_safe: bool = True) -> str:
    """Make a portable attachment filename while retaining the original in metadata."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).rstrip(" .")
    suffix = Path(cleaned).suffix[:20]
    if len(cleaned) > 110:
        cleaned = cleaned[: 110 - len(suffix)] + suffix
    if not cleaned:
        raise ValueError("The attachment filename is empty.")
    if cleaned.split(".")[0].upper() in {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *[f"COM{i}" for i in range(10)],
        *[f"LPT{i}" for i in range(10)],
    }:
        cleaned = "_" + cleaned
    if note_safe and Path(cleaned).suffix.lower() == ".md":
        cleaned += ".txt"  # an imported Markdown original is not a typed vault record
    return cleaned


def needs_copy_decision(source: Path) -> bool:
    """Markdown and originals inside recognizable vaults need a named copy decision."""
    return source.suffix.casefold() in {".md", ".markdown", ".mdx"} or any(
        (parent / ".obsidian").is_dir() or (parent / "_brain/manifest.json").is_file()
        for parent in source.parents
    )


def source_file(path: str, root: Path) -> Path:
    """Resolve an explicitly supplied regular file, refusing linked or runtime sources."""
    source = Path(path).absolute()
    if source.name.startswith(".") or ":" in source.name:
        raise ValueError("Hidden files and alternate data streams are not document sources.")
    for parent in [source, *source.parents]:
        if parent.is_symlink() or parent.is_junction():
            raise ValueError("Linked import sources are refused.")
    if not source.is_file():
        raise ValueError("Supply an existing regular document file.")
    if any(
        part.casefold()
        in {"_brain", ".git", ".codex", ".aws", "node_modules", ".venv", ".brain-runtime"}
        for part in source.parts
    ):
        raise ValueError("Engine, credential and dependency files are not document sources.")
    if source.resolve().is_relative_to((root / "Attachments").resolve()):
        raise ValueError(
            "Use the existing registered document instead of reimporting its attachment."
        )
    return source


def detect(path: Path) -> str:
    """Validate supported document/container signatures without executing contents."""
    suffix = path.suffix.lower()
    if suffix in {
        ".exe",
        ".dll",
        ".com",
        ".bat",
        ".cmd",
        ".ps1",
        ".sh",
        ".py",
        ".js",
        ".vbs",
        ".msi",
        ".scr",
        ".lnk",
        ".url",
        ".pem",
        ".key",
        ".pfx",
        ".p12",
        ".kdbx",
        ".env",
        ".db",
        ".sqlite",
        ".sqlite3",
    }:
        raise ValueError("Executable and credential-container files require a separate workflow.")
    with path.open("rb") as stream:
        head = stream.read(16)
    if head.startswith((b"MZ", b"\x7fELF", b"#!")):
        raise ValueError("Executable content is refused by ordinary document import.")
    expected = {
        ".pdf": b"%PDF-",
        ".png": b"\x89PNG\r\n\x1a\n",
        ".jpg": b"\xff\xd8",
        ".jpeg": b"\xff\xd8",
    }
    if suffix in expected and not head.startswith(expected[suffix]):
        raise ValueError("The file content does not match its extension.")
    if suffix == ".webp" and not (head.startswith(b"RIFF") and head[8:12] == b"WEBP"):
        raise ValueError("The file is not a WebP image.")
    if suffix in {".zip", ".docx", ".xlsx"}:
        if not zipfile.is_zipfile(path):
            raise ValueError("The file is not a valid ZIP-based document container.")
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            member = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml"}.get(suffix)
            if member and member not in names:
                raise ValueError("The container is not the requested Office document format.")
            if any("vbaproject" in name.casefold() for name in names):
                raise ValueError("Macro-bearing documents require a separate import policy.")
    return MEDIA.get(suffix, "application/octet-stream")
