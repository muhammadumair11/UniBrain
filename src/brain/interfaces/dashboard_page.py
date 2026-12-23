"""Build UniBrain City, the local read-only dashboard page."""

import datetime as dt
import hashlib
import json
from importlib.resources import files
from typing import Any

from brain.index.store import Index
from brain.kernel.types import Registry
from brain.read.dashboard import vault_graph

MARKER = '<script type="application/json" id="vault-data"></script>'


def city_snapshot(index: Index, registry: Registry) -> dict[str, Any]:
    """Version only visible content, links and the date used by the night lights."""
    graph = vault_graph(index, registry)
    graph["today"] = dt.date.today().isoformat()
    content = json.dumps(graph, sort_keys=True, allow_nan=False).encode()
    graph["version"] = hashlib.sha256(content).hexdigest()
    return graph


def render_city(index: Index, registry: Registry) -> str:
    """Build the local-only city from the records the dashboard may show."""
    shell = files("brain.interfaces").joinpath("vault_city.html").read_text(encoding="utf-8")
    graph = city_snapshot(index, registry)
    payload = json.dumps(graph, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    return shell.replace(MARKER, MARKER.replace("></script>", f">{payload}</script>"), 1)
