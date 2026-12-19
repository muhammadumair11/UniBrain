"""Commands for confidential access and encrypted secrets."""

from brain.app.command import command
from brain.app.session import Session
from brain.features.common import handlers
from brain.features.secrets import reveal
from brain.kernel import settings as owner_settings
from brain.kernel.envelope import Envelope, failure, response
from brain.kernel.io import fileio
from brain.kernel.notes.catalog import (
    Catalog,
)
from brain.secrets import store as secret_store
from brain.secrets import terminal
from brain.secrets.session_access import UNLOCK_SECONDS
from brain.write import edit


@command(
    "request_confidential",
    "Ask in chat before unlocking purpose-limited confidential access.",
    'request_confidential --purpose "Review my notes"',
    requires_confirmation=True,
)
def request_confidential(session: Session, *, purpose: str) -> Envelope:
    if not session.persistent or not session.started:
        return failure(
            "no-active-session",
            "Confidential access requires an active MCP session.",
            "Begin the MCP session with session_start.",
        )
    if owner_settings.privacy(session.root) == "strict":
        return failure(
            "privacy-strict",
            "This vault's strict privacy profile keeps confidential notes from AI clients.",
            "Change the privacy preference through a chat-confirmed configuration proposal first.",
        )
    purpose = purpose.strip()
    if not purpose or len(purpose) > 600 or not all(char.isprintable() for char in purpose):
        return failure(
            "invalid-purpose",
            "Enter a brief, single-line purpose.",
            "Supply the purpose for confidential access.",
        )
    generation = session.confidential.generation()
    password = reveal.credential_prompt(
        str(session.root),
        session.actor,
        purpose,
        consent=session.current().consent,
        confidential=True,
    )
    if not password:
        raise secret_store.SecretStoreError(
            "The confidential access request was declined or cancelled."
        )
    key = secret_store.authenticate(session.root, password)
    if not session.started or not session.confidential.authorize(purpose, generation, key):
        return failure(
            "session-changed",
            "The session changed during approval.",
            "Request confidential access again if needed.",
        )
    return response(
        {"confidential": True, "purpose": purpose, "expires_in_seconds": UNLOCK_SECONDS}
    )


@command("lock", "Revoke confidential access in the current session.", "lock")
def lock(session: Session) -> Envelope:
    session.confidential.revoke()
    return response({"confidential": False})


@command(
    "secret init", "Set the vault master password privately.", "secret init", private_input=True
)
def secret_init(session: Session) -> Envelope:
    if fileio.vault_path(session.root, secret_store.CONFIG).exists():
        raise secret_store.SecretStoreError(
            "A master password is already configured for this vault."
        )
    secret_store.initialize(session.root, terminal.prompt("New master password: ", confirm=True))
    return response({"configured": True})


@command("secret list", "List secret metadata without values.", "secret list Garden")
def secret_list(
    session: Session, query: str = "", *, purpose: str | None = None, limit: int = 20
) -> Envelope:
    return handlers.search(session, query, types=["secret"], purpose=purpose, limit=limit)


def _save_secret(session: Session, ref: str, *, rotate: bool) -> Envelope:
    catalog = Catalog.scan(session.root)
    path, problem = edit.locate(catalog, ref)
    if path is None:
        assert problem is not None
        return response(issues=[problem])
    entry = catalog.get(path)
    note_id = catalog.id_for_path(path)
    if not entry or entry.type != "secret" or note_id is None:
        return failure(
            "secret-note",
            "Select a secret metadata note with a valid ID.",
            "Use unibrain secret list and select the note by ID.",
        )
    key = secret_store.authenticate(session.root, terminal.prompt("Master password: "))
    secret_store.save(
        session.root,
        note_id,
        key,
        terminal.prompt("New secret value: ", confirm=True),
        rotate=rotate,
    )
    return response({"id": note_id, "stored": True})


@command("secret add", "Store a secret value privately.", "secret add Garden", private_input=True)
def secret_add(session: Session, ref: str) -> Envelope:
    return _save_secret(session, ref, rotate=False)


@command(
    "secret rotate", "Replace a secret value privately.", "secret rotate Garden", private_input=True
)
def secret_rotate(session: Session, ref: str) -> Envelope:
    return _save_secret(session, ref, rotate=True)


@command(
    "secret request",
    "Ask in chat before revealing one secret for the stated purpose.",
    'secret request Garden --purpose "Sign in to the garden account"',
    requires_confirmation=True,
    response_limit="fail",
)
def secret_request(session: Session, ref: str, *, purpose: str) -> Envelope:
    value = reveal.request_value(
        session.index,
        session.registry,
        ref,
        actor=session.actor,
        purpose=purpose,
        consent=session.current().consent,
    )
    return response({"value": value})
