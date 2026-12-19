"""Opt-in local tracing of engine commands .

Off by default. Set `UNIBRAIN_TRACING=1` to send one span per command to an OpenTelemetry
collector on this machine, such as Arize Phoenix (`uvx arize-phoenix serve`, then open
http://localhost:6006). `UNIBRAIN_TRACING_ENDPOINT` changes the collector address; it must point
at localhost, so traces never leave the machine. Tracing needs the `tracing` extra
(`uv sync --extra tracing`).

A span records what a command did, never what it read or wrote: the command name, whether an
owner or an AI called it, whether it succeeded, its error codes, the response size and the
time taken. Arguments, note text and secret values are never attributes.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlsplit

from brain.kernel.env import env_value

ENABLE = "UNIBRAIN_TRACING"
ENDPOINT = "UNIBRAIN_TRACING_ENDPOINT"
DEFAULT_ENDPOINT = "http://localhost:6006/v1/traces"
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

# The tracer while tracing is on; None when off. OpenTelemetry is imported only when a provider
# is set, so the usual case (off) costs every command nothing.
_tracer: Any | None = None
_provider: Any | None = None


class TracingError(RuntimeError):
    pass


def is_local(endpoint: str) -> bool:
    parts = urlsplit(endpoint)
    return parts.scheme in {"http", "https"} and (parts.hostname or "") in LOCAL_HOSTS


def use(provider: Any | None) -> None:
    """Trace through `provider` (an SDK TracerProvider), or stop tracing with None.

    The previous provider is shut down, which flushes and stops its exporter.
    """
    global _tracer, _provider
    if _provider is not None and _provider is not provider:
        _provider.shutdown()
    _provider = provider
    _tracer = None if provider is None else provider.get_tracer("brain")


def enabled() -> bool:
    return _tracer is not None


def configure_from_environment() -> bool:
    """Start exporting if `UNIBRAIN_TRACING` asks for it. Returns whether tracing is on."""
    if env_value("TRACING").strip().casefold() not in {"1", "true", "yes", "on"}:
        return False
    endpoint = env_value("TRACING_ENDPOINT", DEFAULT_ENDPOINT)
    if not is_local(endpoint):
        raise TracingError(
            f"{ENDPOINT} must point at this machine (localhost); traces never leave it."
        )
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError as exc:
        raise TracingError("Tracing needs the tracing extra: uv sync --extra tracing") from exc
    provider = TracerProvider(resource=Resource.create({"service.name": "brain"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    use(provider)
    return True


def safe_configure() -> None:
    """Configure from the environment, warning instead of failing a command."""
    try:
        configure_from_environment()
    except TracingError as exc:
        print(f"unibrain: tracing is off: {exc}", file=sys.stderr)


@contextmanager
def command_span(command: str, actor: str) -> Iterator[dict[str, Any]]:
    """A span around one command. Fill the yielded dict with the safe outcome attributes."""
    outcome: dict[str, Any] = {}
    if _tracer is None:
        yield outcome
        return
    with _tracer.start_as_current_span(f"brain.{command}") as span:
        span.set_attribute("brain.command", command)
        span.set_attribute("brain.actor", "owner" if actor == "owner" else actor.split(":")[0])
        yield outcome
        for key in ("ok", "error_codes", "response_bytes", "items"):
            if key in outcome:
                span.set_attribute(f"brain.{key}", outcome[key])
