"""Authenticated encryption for biometric enrollment templates.

Only derived embeddings are stored - never raw webcam frames. Templates are
serialized to canonical JSON, encrypted with Fernet (AES-128-CBC + HMAC), and
persisted as an opaque token. A SHA-256 digest of the plaintext is kept so
tampering or accidental corruption can be detected without decrypting.

Key handling
------------
Production requires a dedicated ``BIOMETRIC_ENCRYPTION_KEY`` value. Outside
production, a deterministic key is derived from ``JWT_SECRET_KEY`` so local
development and tests work without extra setup. That fallback is deliberately
refused in production.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
from functools import lru_cache
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

LOGGER = logging.getLogger(__name__)
_SALT = b"examora-biometric-template-v1:"


class BiometricCipherError(RuntimeError):
    """Raised when a biometric template cannot be encrypted or verified."""


class BiometricCipher:
    """Small wrapper around Fernet with canonical-JSON helpers."""

    def __init__(self, key: bytes) -> None:
        self._fernet = Fernet(key)

    @classmethod
    def from_material(cls, material: str) -> BiometricCipher:
        digest = hashlib.sha256(_SALT + material.encode("utf-8")).digest()
        return cls(base64.urlsafe_b64encode(digest))

    def encrypt(self, payload: dict[str, Any]) -> str:
        serialized = _canonical_json(payload)
        return self._fernet.encrypt(serialized.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> dict[str, Any]:
        try:
            plaintext = self._fernet.decrypt(token.encode("ascii"))
        except (InvalidToken, ValueError) as error:
            raise BiometricCipherError("Biometric template could not be decrypted.") from error
        try:
            payload = json.loads(plaintext.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise BiometricCipherError("Biometric template is not valid JSON.") from error
        if not isinstance(payload, dict):
            raise BiometricCipherError("Biometric template must be a JSON object.")
        return payload

    @staticmethod
    def digest(payload: dict[str, Any]) -> str:
        return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()

    def verify_digest(self, payload: dict[str, Any], expected: str) -> None:
        if self.digest(payload) != expected:
            raise BiometricCipherError("Biometric template integrity check failed.")


def _canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)


@lru_cache
def get_biometric_cipher() -> BiometricCipher:
    settings = get_settings()
    if settings.biometric_encryption_key is not None:
        material = settings.biometric_encryption_key.get_secret_value()
    else:
        material = settings.jwt_secret_key.get_secret_value()
        if settings.app_env == "production":
            raise BiometricCipherError(
                "BIOMETRIC_ENCRYPTION_KEY is required in production so biometric "
                "templates do not share key material with session tokens."
            )
        LOGGER.warning(
            "BIOMETRIC_ENCRYPTION_KEY is not set; deriving a local development key "
            "from JWT_SECRET_KEY. Set a dedicated key before any real enrollment."
        )
    if len(material) < 32:
        raise BiometricCipherError("BIOMETRIC_ENCRYPTION_KEY must be at least 32 characters.")
    return BiometricCipher.from_material(material)
