"""Recognise earlier unmodified built-in procedures during client provisioning."""

from pathlib import Path

from brain.kernel.blocks.digest import sha256_text

# Digests use normalized LF text from the original and self-contained client editions.
_PREVIOUS = {
    "1e08f0d583affadd581994160d13deae3e2dea1facfa202c1efbe7e57c95ad30": "import/SKILL.md",
    "e09dbfa28958facd8e118f97ac7a20bfd9664574554ac53f048bf5bc62d5fd1a": "import/SKILL.md",
    "5a2524cbce20c5f43faa6384ec4ffa81e81072e20fef451d6bd22e7ab7ed63d5": "import/unibrain.yaml",
    "16fd14f15f3961ba68197d1b443967e437d0e71a60d81b65350358317208afa6": "article/SKILL.md",
    "455c04f23bd1e93c85127d3d9002ca522008b068fe0729f39500aa5e9b03eb4a": "article/SKILL.md",
    "17cb85a390dc42bde3bbc3e81158c4d145abbdec743c434488581becfb5f2b6b": "research/SKILL.md",
    "d3ab98fb8b1b33269b65637bb2934a79f5defeb925045d31d5b1c8f240f6c7a1": "research/SKILL.md",
    "e916b16c98f22e5fc781de62952ace35b49a6eed02fcb39d9c769c22da471d99": "_shared/capture.md",
}


def current_text(path: Path, templates: Path) -> str:
    """Return current instructions for known old releases, keeping local edits intact."""
    text = path.read_text(encoding="utf-8")
    relative = _PREVIOUS.get(sha256_text(text))
    if relative and (templates / relative).is_file():
        return (templates / relative).read_text(encoding="utf-8")
    return text
