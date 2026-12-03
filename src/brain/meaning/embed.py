"""Embedders turn text into vectors that are close when the meanings are close .

Two embedders, chosen by `choose(root)`:

- **fastembed** (the `meaning` extra): a small local ONNX model, by default
  `sentence-transformers/all-MiniLM-L6-v2`. It understands synonyms ("message queue" and
  "Kafka"). The model downloads once on first use, then runs offline on the CPU. Set it in
  `_brain/meaning.yaml`
  (`model: sentence-transformers/all-MiniLM-L6-v2`) or with `UNIBRAIN_EMBEDDING_MODEL`.
- **hashing** (built in, no download): word and spelling fragments hashed into a fixed vector.
  It links forms of the same word ("jogging", "jog") and shared vocabulary, but not synonyms.
  Used when no model is configured or available, so the engine always works.

Both are deterministic, and the embedder's name is stored with the vectors, so a different
embedder triggers a full re-embed. Neither generates text.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from ruamel.yaml import YAML

from brain import env_value

CONFIG = "_brain/meaning.yaml"
STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "for",
        "from",
        "has",
        "have",
        "i",
        "in",
        "is",
        "it",
        "its",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "so",
        "that",
        "the",
        "their",
        "them",
        "they",
        "this",
        "to",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "you",
        "your",
    ]
)


class Embedder(Protocol):
    name: str

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


def _normalise(vector: list[float]) -> list[float]:
    length = math.sqrt(sum(value * value for value in vector))
    return [value / length for value in vector] if length else vector


def words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(char for char in plain if not unicodedata.combining(char)).casefold()
    return [w for w in re.findall(r"[a-z0-9]+", plain) if len(w) > 1 and w not in STOPWORDS]


def stem(word: str) -> str:
    """A small suffix stemmer: knees -> knee, jogging -> jog, studies -> study."""
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    for suffix in ("ingly", "ings", "ing", "edly", "ed", "ly", "er"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "aeiouls":
                word = word[:-1]
            return word
    if word.endswith("sses"):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


class HashingEmbedder:
    """Words, word stems and 4-letter fragments hashed into 512 signed dimensions."""

    name = "hashing-v2"
    dims = 512

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dims
        for word in words(text):
            root = stem(word)
            features = [("w:" + word, 0.5), ("s:" + root, 1.0)]
            padded = f"<{root}>"
            features += [("g:" + padded[i : i + 4], 0.15) for i in range(len(padded) - 3)]
            for feature, weight in features:
                digest = int.from_bytes(hashlib.blake2b(feature.encode(), digest_size=8).digest())
                sign = 1.0 if digest >> 63 else -1.0
                vector[digest % self.dims] += sign * weight
        return _normalise(vector)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]


class FastEmbedder:
    """A local ONNX sentence model through fastembed (the `meaning` extra)."""

    def __init__(self, model: str) -> None:
        from fastembed import TextEmbedding  # optional dependency

        self.name = f"fastembed:{model}"
        self._model: Any = TextEmbedding(model)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [_normalise([float(x) for x in vector]) for vector in self._model.embed(list(texts))]


def configured_model(root: Path) -> str | None:
    if configured := env_value("EMBEDDING_MODEL"):
        return configured
    path = root / CONFIG
    if path.is_file():
        data = YAML(typ="safe").load(path.read_text(encoding="utf-8")) or {}
        model = data.get("model") if isinstance(data, dict) else None
        return model if isinstance(model, str) and model.strip() else None
    return None


def choose(root: Path) -> Embedder:
    """The configured model when it can load, otherwise the built-in hashing embedder."""
    model = configured_model(root)
    if model:
        try:
            return load_model(model)
        except Exception:  # missing extra, failed download: keep working without it
            pass
    return HashingEmbedder()


@lru_cache(maxsize=2)
def load_model(model: str) -> FastEmbedder:
    """Reuse a loaded local model across queries."""
    return FastEmbedder(model)
