"""Ephemeral confidential access for one MCP session."""

from contextlib import suppress
from pathlib import Path
from threading import Lock, Timer
from time import monotonic

UNLOCK_SECONDS = 600


class ConfidentialGrant:
    def __init__(self) -> None:
        self._mutex = Lock()
        self._generation = 0
        self._purpose = ""
        self._until = 0.0
        self._key: bytes | None = None
        self._timer: Timer | None = None
        self._deliveries: list[Path] = []

    def retain(self, path: Path, purpose: str | None, generation: int) -> bool:
        """Bind a private temporary file to this exact active grant."""
        with self._mutex:
            if (
                self._key is None
                or generation != self._generation
                or monotonic() >= self._until
                or (purpose or "").strip().casefold() != self._purpose
            ):
                return False
            self._deliveries.append(path)
            return True

    def generation(self) -> int:
        with self._mutex:
            return self._generation

    def authorize(self, purpose: str, generation: int, key: bytes) -> bool:
        with self._mutex:
            if generation != self._generation:
                return False
            self._clear()
            self._purpose = purpose.strip().casefold()
            self._until = monotonic() + UNLOCK_SECONDS
            self._key = key
            self._timer = Timer(UNLOCK_SECONDS, self._expire, args=(self._generation,))
            self._timer.daemon = True
            self._timer.start()
            return True

    def active(self, purpose: str | None) -> tuple[int, bytes] | None:
        with self._mutex:
            if self._key is None:
                return None
            if monotonic() >= self._until:
                self._clear()
            elif (purpose or "").strip().casefold() == self._purpose:
                return self._generation, self._key
            return None

    def revoke(self) -> None:
        with self._mutex:
            self._clear()

    def _expire(self, generation: int) -> None:
        with self._mutex:
            if generation == self._generation:
                self._clear()

    def _clear(self) -> None:
        for path in self._deliveries:
            with suppress(OSError):
                path.unlink(missing_ok=True)
        self._deliveries.clear()
        self._generation += 1
        self._purpose = ""
        self._until = 0.0
        self._key = None
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
