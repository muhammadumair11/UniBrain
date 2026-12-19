"""Stored note vectors behind the ``VectorSource`` port (``kernel/ports.py``)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from brain.meaning.embed import Embedder
from brain.meaning.store import read_vectors


@dataclass(frozen=True)
class StoredVectors:
    root: Path
    embedder: Embedder

    def vectors(self, only: set[str]) -> dict[str, list[list[float]]]:
        return read_vectors(self.root, only, self.embedder)
