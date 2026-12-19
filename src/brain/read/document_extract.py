"""Bounded local text readers. Originals never depend on optional extraction packages."""

from __future__ import annotations

import importlib
import json
import sys
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from brain.kernel.assets import TEXT_EXTENSIONS

MAX_TEXT = 2_000_000
MAX_EXPANDED = 32 * 1024 * 1024
MAX_UNITS = 500


def _xml(archive: zipfile.ZipFile, name: str) -> ElementTree.Element:
    data = archive.read(name)
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("Document XML with entity declarations is refused.")
    return ElementTree.fromstring(data)


def _office(path: Path, suffix: str) -> list[dict[str, str]]:
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) > 2048 or sum(m.file_size for m in members) > MAX_EXPANDED:
            raise ValueError("The document exceeds container extraction limits.")
        if suffix == ".docx":
            names = [
                n
                for n in archive.namelist()
                if n.startswith("word/")
                and (
                    n == "word/document.xml"
                    or any(v in n for v in ("header", "footer", "footnotes", "endnotes"))
                )
                and n.endswith(".xml")
            ]
            if len(names) > MAX_UNITS:
                raise ValueError("The document exceeds the part extraction limit.")
            return [
                {
                    "label": name,
                    "text": "\n".join(
                        "".join(p.itertext())
                        for p in _xml(archive, name).iter()
                        if p.tag.endswith("}p")
                    ),
                }
                for name in sorted(names)[:MAX_UNITS]
            ]
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            shared = [
                "".join(n.itertext())
                for n in _xml(archive, "xl/sharedStrings.xml")
                if n.tag.endswith("}si")
            ]
        names = sorted(
            n
            for n in archive.namelist()
            if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
        )
        if len(names) > MAX_UNITS:
            raise ValueError("The workbook exceeds the sheet extraction limit.")
        units = []
        count = 0
        for name in names[:MAX_UNITS]:
            cells = []
            for cell in _xml(archive, name).iter():
                if not cell.tag.endswith("}c"):
                    continue
                count += 1
                if count > 100_000:
                    raise ValueError("The workbook exceeds the cell extraction limit.")
                value = "".join(cell.itertext())
                if cell.get("t") == "s":
                    value = shared[int(value)]
                cells.append(f"{cell.get('r', '')}: {value}")
            units.append({"label": name, "text": "\n".join(cells)})
        return units


def extract(path: Path, original_name: str) -> dict[str, Any]:
    """Read text and boundaries without evaluating document code, links or formulas."""
    suffix = Path(original_name).suffix.lower()
    try:
        if suffix in TEXT_EXTENSIONS:
            if path.stat().st_size > MAX_TEXT:
                raise ValueError("The text original exceeds the extraction limit.")
            units = [{"label": "text", "text": path.read_text(encoding="utf-8-sig")}]
        elif suffix in {".docx", ".xlsx"}:
            units = _office(path, suffix)
        elif suffix == ".pdf":
            library = importlib.import_module("pypdf")
            reader = library.PdfReader(path)
            if reader.is_encrypted or len(reader.pages) > MAX_UNITS:
                raise ValueError("Encrypted or over-limit PDFs cannot be extracted.")
            units = [
                {"label": f"page {i + 1}", "text": page.extract_text() or ""}
                for i, page in enumerate(reader.pages)
            ]
        else:
            return {"status": "unsupported", "units": [], "warnings": ["Original retained."]}
        if sum(len(u["text"]) for u in units) > MAX_TEXT:
            raise ValueError("The extracted text exceeds its output limit.")
        status = "extracted" if any(u["text"].strip() for u in units) else "no-text"
        warnings = ["Derived text may lose layout; inspect the original for fidelity."]
        if status == "no-text":
            warnings.append("No embedded text was found; OCR or visual review may be needed.")
        return {
            "status": status,
            "units": units,
            "warnings": warnings,
        }
    except ModuleNotFoundError:
        return {
            "status": "missing-extractor",
            "units": [],
            "warnings": ["Install the documents extra for local PDF text extraction."],
        }
    except Exception:
        return {
            "status": "failed",
            "units": [],
            "warnings": ["Extraction failed or exceeded a safety limit; original retained."],
        }


def main() -> None:
    """Private worker entry point; the caller imposes a timeout and output-file bound."""
    path, original_name, output = sys.argv[1:]
    Path(output).write_text(json.dumps(extract(Path(path), original_name)), encoding="utf-8")


if __name__ == "__main__":
    main()
