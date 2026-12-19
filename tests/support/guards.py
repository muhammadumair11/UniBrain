"""What no test may do on the owner's screen (open the private window, a browser or an app),
and one cost no test needs to pay (the deliberately slow vault key derivation).

A test that needs a password or a Confirm click scripts it through ``Env``. The same guards are
installed by the pytest fixture (in-process tests) and by the scenario launcher (subprocesses).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


def _refuse_window(*_args: Any, **_kwargs: Any) -> Any:
    from brain.secrets.store import SecretStoreError

    raise SecretStoreError("Tests never open the private window; script Env instead.")


def _refuse_browser(*_args: Any, **_kwargs: Any) -> bool:
    raise RuntimeError("Tests never open a browser or an app; give Env an open_url stub.")


def _quick_derive(password: str, salt: bytes) -> bytes:
    """The vault key derivation at a test cost. Real vaults use a deliberately slow setting;
    every vault a test makes is created and unlocked under this same function."""
    import hashlib

    return hashlib.scrypt(password.encode(), salt=salt, n=2**10, r=8, p=1, dklen=32)


class _StubEmbedder:
    """A deterministic offline embedder: no test ever downloads the real model."""

    name = "fastembed:stub"
    dims = 512

    def __init__(self, model: str, *, cached_only: bool = False) -> None: ...

    def embed(self, texts: Any) -> list[list[float]]:
        import hashlib
        import re

        vectors = []
        for text in texts:
            vector = [0.0] * self.dims
            for word in set(re.findall(r"[a-z0-9]+", str(text).casefold())):
                digest = int.from_bytes(hashlib.blake2b(word.encode(), digest_size=8).digest())
                sign = 1.0 if digest >> 63 else -1.0
                vector[digest % self.dims] += sign
            norm = sum(value * value for value in vector) ** 0.5 or 1.0
            vectors.append([value / norm for value in vector])
        return vectors


def patches() -> list[tuple[Any, str, Callable[..., Any]]]:
    import webbrowser

    from brain.meaning import embed as meaning_embed
    from brain.onboarding.setup import env
    from brain.secrets import store, terminal, window

    return [
        (store, "_derive", _quick_derive),
        (window, "ask", _refuse_window),
        (terminal, "interactive", lambda: False),
        (env, "open_url", lambda _url: None),
        (webbrowser, "open", _refuse_browser),
        (meaning_embed, "FastEmbedder", _StubEmbedder),
    ]


def install() -> None:
    """For a subprocess: apply the guards for the life of the process."""
    for target, name, value in patches():
        setattr(target, name, value)
