"""Password hashing (argon2id), session tokens, API keys (FR-A4) and SecretBox, the encryption of
stored secrets (NFR-S6)."""

import base64
import hashlib
import os
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.settings import Settings

API_KEY_START = "am_live_"
WEBHOOK_START = "whsec_"
API_KEY_PREFIX_LENGTH = len(API_KEY_START) + 4  # the part that stays readable

_hasher = PasswordHasher()  # argon2id with the library defaults

SECRET_VERSION = 0x01
NONCE_BYTES = 12
MIN_BLOB = 1 + NONCE_BYTES + 16  # version, nonce, the GCM tag of an empty plaintext
# Fake mode stores only FakeAggregator keys, and the API and worker processes must agree.
_FAKE_MODE_KEY = b"automarketer-fake-mode-key-00032"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def new_api_key() -> str:
    return API_KEY_START + secrets.token_hex(24)


def new_webhook_secret() -> str:
    return WEBHOOK_START + secrets.token_hex(24)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class SecretUnreadable(Exception):
    """A stored secret that this key cannot read: another key, another AAD, or damaged."""


class SecretBox:
    """AES-256-GCM; a blob is version(1) || nonce(12) || ciphertext || tag(16)."""

    def __init__(self, key: bytes) -> None:
        self._aead = AESGCM(key)

    def encrypt(self, plaintext: str, aad: bytes) -> bytes:
        nonce = os.urandom(NONCE_BYTES)
        return bytes([SECRET_VERSION]) + nonce + self._aead.encrypt(nonce, plaintext.encode(), aad)

    def decrypt(self, blob: bytes, aad: bytes) -> str:
        if len(blob) < MIN_BLOB or blob[0] != SECRET_VERSION:
            raise SecretUnreadable
        nonce, sealed = blob[1 : 1 + NONCE_BYTES], blob[1 + NONCE_BYTES :]
        try:
            return self._aead.decrypt(nonce, sealed, aad).decode()
        except (InvalidTag, UnicodeDecodeError):
            raise SecretUnreadable from None


def secret_box(settings: Settings) -> SecretBox:
    """The box over TOKEN_ENCRYPTION_KEY (required with PROVIDERS=real, so unset means fake)."""
    key = settings.token_encryption_key
    if key is None:
        return SecretBox(_FAKE_MODE_KEY)
    return SecretBox(base64.b64decode(key.get_secret_value(), validate=True))
