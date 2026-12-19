"""Parse YAML safely: the one place the engine builds a safe YAML loader."""

from __future__ import annotations

import copy
from collections import OrderedDict
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

# Parsed files, keyed by their text. The pure-Python parser is slow and the same type
# definitions (and every vault's copies of them) are read on every command. The same text always
# parses to the same data, so an entry is never stale. Callers get a copy they may change.
_CACHE: OrderedDict[str, Any] = OrderedDict()
_CACHE_SIZE = 512


def load_yaml(text: str) -> Any:
    """Parse YAML text with the safe loader. Raises ``YAMLError`` on invalid YAML."""
    return YAML(typ="safe").load(text)


def read_yaml(path: Path) -> Any:
    """Read a UTF-8 YAML file and parse it with the safe loader."""
    key = path.read_text(encoding="utf-8")
    if key in _CACHE:
        _CACHE.move_to_end(key)
        return copy.deepcopy(_CACHE[key])
    data = load_yaml(key)
    _CACHE[key] = data
    if len(_CACHE) > _CACHE_SIZE:
        _CACHE.popitem(last=False)
    return copy.deepcopy(data)


# Parsed frontmatter by its exact text. The round-trip parser (it keeps comments and quoting)
# is slow and one command parses the same note many times (index, validation, policy). Every
# caller gets its own deep copy, so an edit never reaches the cache; failures are not cached.
_ROUNDTRIP: OrderedDict[str, Any] = OrderedDict()
_ROUNDTRIP_SIZE = 4096


def roundtrip_yaml() -> YAML:
    """The round-trip loader and dumper notes use: quotes kept, long values never wrapped."""
    yaml = YAML(typ="rt")
    yaml.preserve_quotes = True
    yaml.width = 4096
    return yaml


def parse_roundtrip(text: str) -> Any:
    """Parse with the round-trip loader. Raises ``YAMLError`` on invalid YAML."""
    if text in _ROUNDTRIP:
        _ROUNDTRIP.move_to_end(text)
        return copy.deepcopy(_ROUNDTRIP[text])
    loaded = roundtrip_yaml().load(text)
    _ROUNDTRIP[text] = loaded
    if len(_ROUNDTRIP) > _ROUNDTRIP_SIZE:
        _ROUNDTRIP.popitem(last=False)
    return copy.deepcopy(loaded)
