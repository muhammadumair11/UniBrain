"""Embedders turn text into vectors that are close when the meanings are close.

The one embedder is **fastembed**: a small local ONNX sentence model, by default
`sentence-transformers/all-MiniLM-L6-v2`. It understands synonyms ("message queue" and
"Kafka"). The model downloads once on first use, then runs offline on the CPU. Set it in
`_brain/meaning.yaml`
(`model: sentence-transformers/all-MiniLM-L6-v2`) or with `UNIBRAIN_EMBEDDING_MODEL`.

Meaning search is required, never optional: a model that cannot load raises
`MeaningUnavailable` instead of degrading to weaker matching. The embedder is deterministic,
and its name is stored with the vectors, so a different model triggers a full re-embed. It
never generates text.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from brain.kernel.blocks.yaml_text import read_yaml
from brain.kernel.env import env_value

CONFIG = "_brain/meaning.yaml"
DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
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


class MeaningUnavailable(RuntimeError):
    """Meaning search requires the configured embedding model and it cannot load."""

    def __init__(self, reason: str, fix: str) -> None:
        super().__init__(f"{reason} {fix}")
        self.reason = reason
        self.fix = fix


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


class FastEmbedder:
    """A local ONNX sentence model through fastembed."""

    def __init__(self, model: str, *, cached_only: bool = False) -> None:
        from fastembed import TextEmbedding

        self.name = f"fastembed:{model}"
        self._model: Any = TextEmbedding(model, local_files_only=cached_only)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [_normalise([float(x) for x in vector]) for vector in self._model.embed(list(texts))]


def configured_model(root: Path) -> str:
    """The configured embedding model, or the built-in default when nothing is set."""
    if configured := env_value("EMBEDDING_MODEL"):
        return configured
    path = root / CONFIG
    if path.is_file():
        data = read_yaml(path) or {}
        model = data.get("model") if isinstance(data, dict) else None
        if isinstance(model, str) and model.strip():
            return model
    return DEFAULT_MODEL


def choose(root: Path) -> Embedder:
    """The configured embedding model. Raises MeaningUnavailable when it cannot load."""
    return load_model(configured_model(root))


@lru_cache(maxsize=2)
def load_model(model: str, *, cached_only: bool = False) -> FastEmbedder:
    """Reuse a loaded local model across queries. A model that cannot load is an error."""
    try:
        if cached_only:
            return FastEmbedder(model, cached_only=True)
        return FastEmbedder(model)
    except Exception as exc:
        if cached_only:
            raise MeaningUnavailable(
                f"The local copy of {model!r} is missing or could not load.",
                "Run `unibrain doctor` with internet access to download or diagnose the model.",
            ) from exc
        raise MeaningUnavailable(
            f"Meaning search requires {model!r}, which could not load: {exc}.",
            "Check the configured model and access to Hugging Face, then retry "
            "`unibrain doctor` from the installed runtime.",
        ) from exc
