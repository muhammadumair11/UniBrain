"""Small vaults for invariant tests: a template copy plus generated notes that link."""

import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from brain.onboarding import vault

TITLES = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta"]


def note(title: str, links: list[str], body: str = "", **fields: object) -> str:
    extra = "".join(f"{key}: {value}\n" for key, value in fields.items())
    linked = " ".join(f"[[{target}]]" for target in links)
    return f"---\ntype: note\ntitle: {title}\n{extra}---\n{body}\n{linked}\n"


@contextmanager
def template_vault() -> Iterator[Path]:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "vault"
        shutil.copytree(vault.TEMPLATE_ROOT, root)
        yield root


def write(root: Path, title: str, text: str | None) -> None:
    path = root / "06 Notes" / f"{title}.md"
    if text is None:
        path.unlink(missing_ok=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")
