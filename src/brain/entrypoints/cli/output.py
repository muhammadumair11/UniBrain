"""Print an envelope: readable JSON when it fits, compact JSON otherwise."""

import json

from brain.interfaces.interaction import TERMINAL
from brain.kernel.envelope import DEFAULT_BYTES, Envelope, encode


def emit(result: Envelope, *, compact: bool = False) -> int:
    pretty = None if compact else json.dumps(result, ensure_ascii=True, indent=2, allow_nan=False)
    TERMINAL.tell(pretty if pretty and len(pretty) <= DEFAULT_BYTES else encode(result))
    return 0 if result["ok"] else 1
