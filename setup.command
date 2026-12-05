#!/bin/sh
set -eu
cd "$(dirname "$0")"
if ! command -v uv >/dev/null 2>&1; then
    installer="$(mktemp)"
    trap 'rm -f "$installer"' EXIT HUP INT TERM
    curl --proto '=https' --tlsv1.2 -fsSLo "$installer" https://astral.sh/uv/0.13.11/install.sh
    UV_UNMANAGED_INSTALL="$PWD/.brain-uv" sh "$installer"
    PATH="$PWD/.brain-uv:$PATH"
    export PATH
fi
export UV_PROJECT_ENVIRONMENT="$PWD/.brain-runtime"
uv sync --no-dev --extra mcp --extra meaning
if [ "$#" -eq 0 ]; then
    uv run --no-sync unibrain manage
else
    uv run --no-sync unibrain setup "$@"
fi
