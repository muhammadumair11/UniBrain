"""Search-quality benchmark on a fixed, generated vault: how often the top results of `find` and
`context` are on topic, and how fast they come back. Slow, so it runs only when asked:
``UNIBRAIN_BENCH=1 uv run pytest tests/bench -n 0 -s`` (or ``nox -s bench``)."""

import hashlib
import os
import random
import re
import shutil
import statistics
import time
from pathlib import Path

import pytest

from brain.app.bus import dispatch
from brain.app.session import Session
from brain.meaning import embed as meaning_embed
from brain.onboarding import gate, vault

pytestmark = pytest.mark.skipif(not os.environ.get("UNIBRAIN_BENCH"), reason="UNIBRAIN_BENCH=1")


class _LexicalEmbedder:
    """Offline stand-in for the real model: words hashed into 512 signed dimensions."""

    name = "bench-lexical"
    dims = 512

    def __init__(self, model: str) -> None: ...

    def embed(self, texts):
        vectors = []
        for text in texts:
            vector = [0.0] * self.dims
            for word in set(re.findall(r"[a-z0-9]+", text.casefold())):
                digest = int.from_bytes(hashlib.blake2b(word.encode(), digest_size=8).digest())
                sign = 1.0 if digest >> 63 else -1.0
                vector[digest % self.dims] += sign
            norm = sum(value * value for value in vector) ** 0.5 or 1.0
            vectors.append([value / norm for value in vector])
        return vectors


TOPICS = {
    "baking": ["sourdough", "flour", "oven", "starter", "crust", "dough", "yeast", "proof"],
    "garden": ["tomato", "compost", "seedling", "mulch", "soil", "prune", "harvest", "bed"],
    "finance": ["budget", "savings", "invoice", "tax", "pension", "expense", "loan", "rate"],
    "running": ["marathon", "pace", "tempo", "stride", "shoes", "interval", "recovery", "race"],
    "python": [
        "function",
        "pytest",
        "typing",
        "module",
        "decorator",
        "asyncio",
        "package",
        "class",
    ],
    "travel": ["passport", "flight", "itinerary", "hotel", "visa", "luggage", "train", "border"],
}
NOISE = ["today", "notes", "idea", "remember", "later", "maybe", "good", "week"]
QUERIES = [(topic, " ".join(words[i : i + 2])) for topic, words in TOPICS.items() for i in (0, 4)]
PER_TOPIC, TOP = 20, 5


def _vault(root: Path) -> None:
    shutil.copytree(vault.TEMPLATE_ROOT, root)
    (root / "06 Notes").mkdir(exist_ok=True)
    rng = random.Random(7)
    for topic, words in TOPICS.items():
        for n in range(PER_TOPIC):
            title = f"{topic.title()} {n:02d}"
            text = " ".join(rng.choice(words) for _ in range(12))
            other = rng.choice([t for t in TOPICS if t != topic])
            text += " " + " ".join(rng.choice(NOISE + TOPICS[other][:1]) for _ in range(6))
            link = f"[[{topic.title()} {(n + 1) % PER_TOPIC:02d}]]"
            body = f"---\ntype: note\ntitle: {title}\n---\n{text}\n\nSee {link}.\n"
            (root / "06 Notes" / f"{title}.md").write_text(body, encoding="utf-8")


def _on_topic(paths: list[str], topic: str) -> float:
    top = paths[:TOP]
    return sum(f"/{topic.title()} " in p for p in top) / TOP if top else 0.0


def test_retrieval_quality_and_speed(tmp_path, monkeypatch) -> None:
    root = tmp_path / "vault"
    _vault(root)
    monkeypatch.setattr(gate, "check", lambda *_, **__: None)
    monkeypatch.setattr(gate, "status", lambda *_, **__: {"ready": True, "stage": "ready"})
    monkeypatch.setattr(meaning_embed, "FastEmbedder", _LexicalEmbedder)
    session = Session(root, "ai:bench", persistent=True)
    dispatch(session, "session_start", {})
    dispatch(session, "find", {"query": "warm up"})  # first call builds the index
    scores: dict[str, list[float]] = {"find": [], "context": []}
    times: dict[str, list[float]] = {"find": [], "context": []}
    for topic, query in QUERIES:
        for name, args in (
            ("find", {"query": query}),
            ("context", {"query": query, "purpose": "benchmark"}),
        ):
            start = time.perf_counter()
            result = dispatch(session, name, args)
            times[name].append(time.perf_counter() - start)
            assert result["ok"], result
            found = [h["path"] for h in result["data"]["hits" if name == "find" else "items"]]
            scores[name].append(_on_topic(found, topic))
    report = {
        name: (round(statistics.mean(scores[name]), 2), round(statistics.median(times[name]), 3))
        for name in scores
    }
    print(f"\nretrieval benchmark (precision@{TOP}, median seconds): {report}")
    assert report["find"][0] >= 0.9 and report["context"][0] >= 0.9, report
    assert report["find"][1] < 0.5 and report["context"][1] < 2.0, report
