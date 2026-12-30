"""Authenticated encryption for server-side delegated credentials."""

import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .errors import AuthError


class CredentialCipher:
    def __init__(self, key_id: str, key: bytes):
        if not 1 <= len(key_id) <= 64 or len(key) != 32:
            raise ValueError("Invalid Portal credential encryption configuration")
        self.key_id = key_id
        self._cipher = AESGCM(key)

    def seal(self, value: str, context: bytes) -> bytes:
        nonce = secrets.token_bytes(12)
        return nonce + self._cipher.encrypt(nonce, value.encode("utf-8"), context)

    def open(self, key_id: str, ciphertext: bytes, context: bytes) -> str:
        if key_id != self.key_id or len(ciphertext) < 28:
            raise AuthError("service_unavailable")
        try:
            return self._cipher.decrypt(ciphertext[:12], ciphertext[12:], context).decode("utf-8")
        except (InvalidTag, UnicodeError, ValueError):
            raise AuthError("service_unavailable") from None
