# Tracing Uni-Brain locally

Uni-Brain can record one trace span for every command it runs, so you can see which tools an AI
called, in what order, how long each took and which ones failed. Tracing is **off by
default** and **never leaves your machine**.

## Turn it on

1. Install the tracing extra: `uv sync --extra tracing`.
2. Start a local viewer, for example Arize Phoenix: `uvx arize-phoenix serve`.
3. Run Uni-Brain with `UNIBRAIN_TRACING=1` set, for example in your AI client's MCP configuration or
   in the terminal: `UNIBRAIN_TRACING=1 uv run unibrain --vault "My Uni-Brain" find garden`.
4. Open http://localhost:6006 to see the traces.

`UNIBRAIN_TRACING_ENDPOINT` changes where spans are sent. It must be an address on this machine
(`localhost`, `127.0.0.1` or `::1`); anything else is refused and tracing stays off.

## What a span contains

| Attribute | Example |
|---|---|
| `brain.command` | `find`, `read`, `write`, or `unknown` for a name that is not a command |
| `brain.actor` | `owner` or `ai` (never the client's name) |
| `brain.ok` | `true` or `false` |
| `brain.error_codes` | `["not-found"]` |
| `brain.response_bytes` | `1840` |

A span never contains the command's arguments, note titles, note text, search words, purposes or
secret values.
