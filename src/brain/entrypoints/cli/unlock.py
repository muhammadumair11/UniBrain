"""Run one confidential read or encrypted write after the owner enters the master password."""

from pathlib import Path

from brain.app import registry
from brain.app.bus import dispatch
from brain.app.session import Session
from brain.entrypoints.cli.inputs import input_record
from brain.entrypoints.cli.parser import Parser
from brain.interfaces.interaction import TERMINAL, ArgumentError
from brain.kernel.access.visibility import Access
from brain.kernel.envelope import Envelope
from brain.kernel.notes.record import RecordError, from_input
from brain.secrets import store as secret_store


def unlocked_command(root: Path, argv: list[str], max_bytes: int | None) -> Envelope:
    nested = vars(Parser().parse_args(argv[1:] if argv[:1] == ["--"] else argv))
    if nested.pop("vault") or nested.pop("client") or nested.pop("acting_role"):
        raise ArgumentError("Set up the vault before entering private credentials.")
    nested.pop("json")
    name = nested.pop("_command")
    command = registry.engine_commands().get(name)
    if not ((command and command.confidential_read) or name in {"write", "view export"}):
        raise ArgumentError("Supply a read command or an encrypted write after unlock.")
    if max_bytes is not None:
        nested.setdefault("max_bytes", max_bytes)
    key = secret_store.authenticate(root, TERMINAL.password("Master password: "))
    if name == "write":
        nested["content"] = input_record(nested["content"])
        # Validate the encryption opt-in before the write handler can persist any input.
        try:
            encrypted = from_input(nested["content"]).fields.get("encrypted") is True
        except RecordError:
            encrypted = False
        if not encrypted:
            raise ArgumentError("An unlocked write requires encrypted: true in the note.")
    return dispatch(
        Session(root, "owner", access=Access(confidential=True, note_key=key)), name, nested
    )
