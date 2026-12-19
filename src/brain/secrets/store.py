"""Authenticated, per-vault storage for secret values."""

import base64
import binascii
import hashlib
import json
import secrets
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from brain.kernel.errors import BrainError
from brain.kernel.io import fileio
from brain.kernel.io.lock import vault_lock
from brain.kernel.notes.ids import is_valid_id

CONFIG = "_brain/secrets/master.json"
_VERIFIER_AAD = b"brain:master:v1"
_VERIFIER = b"brain vault master key v1"


class SecretStoreError(BrainError, ValueError):
    """An expected setup, authentication or storage problem with no secret contents."""

    code = "secret-store"
    fix = "Check the vault and run unibrain secret --help."


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**17, r=8, p=1, dklen=32, maxmem=256 * 1024 * 1024
    )


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _seal(key: bytes, plaintext: bytes, aad: bytes) -> dict[str, str]:
    nonce = secrets.token_bytes(12)
    return {"nonce": _b64(nonce), "ciphertext": _b64(AESGCM(key).encrypt(nonce, plaintext, aad))}


def _open(key: bytes, packet: dict[str, Any], aad: bytes) -> bytes:
    nonce = base64.b64decode(packet["nonce"], validate=True)
    if len(nonce) != 12:
        raise ValueError("invalid nonce")
    encrypted = base64.b64decode(packet["ciphertext"], validate=True)
    return AESGCM(key).decrypt(nonce, encrypted, aad)


def initialize(root: Path, password: str) -> None:
    if not password:
        raise SecretStoreError("Choose a nonempty master password.")
    salt = secrets.token_bytes(16)
    key = _derive(password, salt)
    packet = {"version": 1, "salt": _b64(salt), **_seal(key, _VERIFIER, _VERIFIER_AAD)}
    with vault_lock(root, by="owner"):
        try:
            fileio.write_new(root, CONFIG, json.dumps(packet) + "\n")
        except FileExistsError:
            raise SecretStoreError(
                "A master password is already configured for this vault."
            ) from None


def authenticate(root: Path, password: str) -> bytes:
    text = fileio.read_text(root, CONFIG)
    if text is None:
        raise SecretStoreError("Configure the vault master password with unibrain secret init.")
    try:
        packet = json.loads(text)
        salt = base64.b64decode(packet["salt"], validate=True)
        if packet["version"] != 1 or len(salt) != 16:
            raise ValueError("invalid vault key configuration")
        key = _derive(password, salt)
        if _open(key, packet, _VERIFIER_AAD) != _VERIFIER:
            raise ValueError("invalid master verifier")
    except (InvalidTag, ValueError, TypeError, KeyError, binascii.Error):
        raise SecretStoreError(
            "The master password is incorrect or the vault key file is damaged."
        ) from None
    return key


def _record(note_id: str) -> tuple[str, bytes]:
    if not is_valid_id(note_id):
        raise SecretStoreError("A valid secret-note ID is required.")
    return f"_brain/secrets/{note_id}.enc", f"brain:secret:v1:{note_id}".encode()


def save(root: Path, note_id: str, key: bytes, value: str, *, rotate: bool = False) -> None:
    if not value:
        raise SecretStoreError("Enter a nonempty secret value.")
    path, aad = _record(note_id)
    packet = json.dumps({"version": 1, **_seal(key, value.encode(), aad)}) + "\n"
    with vault_lock(root, by="owner"):
        try:
            if rotate:
                _read_packet(root, path, key, aad)
                fileio.replace(root, path, packet)
            else:
                fileio.write_new(root, path, packet)
        except FileExistsError:
            raise SecretStoreError(
                "This secret already has a value. Use unibrain secret rotate."
            ) from None


def _stored_packet(root: Path, path: str) -> str:
    text = fileio.read_text(root, path)
    if text is None:
        raise SecretStoreError("This secret has no stored value. Use unibrain secret add.")
    return text


def encrypted_value(root: Path, note_id: str) -> str:
    path, _ = _record(note_id)
    return _stored_packet(root, path)


def _read_packet(root: Path, path: str, key: bytes, aad: bytes) -> bytes:
    return _decrypt_packet(_stored_packet(root, path), key, aad)


def decrypt_value(note_id: str, text: str, key: bytes) -> str:
    _, aad = _record(note_id)
    return _decrypt_packet(text, key, aad).decode("utf-8")


def _decrypt_packet(text: str, key: bytes, aad: bytes) -> bytes:
    try:
        packet = json.loads(text)
        if packet["version"] != 1:
            raise ValueError("invalid secret format")
        return _open(key, packet, aad)
    except (InvalidTag, ValueError, TypeError, KeyError, binascii.Error):
        raise SecretStoreError("The stored value could not be authenticated.") from None
