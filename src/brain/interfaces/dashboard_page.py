"""Export the local read-only dashboard as a standalone page."""

import datetime as dt
import hashlib
import json
from importlib.resources import files
from pathlib import Path
from typing import Any

from brain.index.store import Index
from brain.kernel.types import Registry
from brain.read.dashboard import atlas

MARKER = '<script type="application/json" id="vault-data"></script>'


def atlas_template() -> str:
    return files("brain.interfaces").joinpath("vault_atlas.html").read_text(encoding="utf-8")


def render(index: Index, registry: Registry, *, live: bool = False) -> str:
    """Render the atlas from the current vault index."""
    template = atlas_template()
    data = {**atlas(index, registry), "live": live}
    payload = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c")
    return template.replace(MARKER, MARKER.replace("></script>", f">{payload}</script>"), 1)


def city_snapshot(index: Index, registry: Registry) -> dict[str, Any]:
    """Version only visible content, links and the date used by the night lights."""
    graph = atlas(index, registry, city=True)
    graph["today"] = dt.date.today().isoformat()
    content = json.dumps(graph, sort_keys=True, allow_nan=False).encode()
    graph["version"] = hashlib.sha256(content).hexdigest()
    return graph


def render_city(index: Index, registry: Registry) -> str:
    """Build the local-only city with the same visibility rules as Atlas."""
    shell = files("brain.interfaces").joinpath("vault_city.html").read_text(encoding="utf-8")
    graph = city_snapshot(index, registry)
    payload = json.dumps(graph, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    return shell.replace(MARKER, MARKER.replace("></script>", f">{payload}</script>"), 1)


def export(root: Path, registry: Registry, output: Path) -> None:
    """Write a new snapshot outside the vault using visibility-filtered data."""
    target = output.resolve()
    if target.is_relative_to(root.resolve()):
        raise ValueError("Save the dashboard snapshot outside the vault.")
    html = render(Index(root), registry)  # one export is one operation: its own index handle
    with target.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(html)
