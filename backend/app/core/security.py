from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

password_hasher = PasswordHasher()
_dummy_password_hash = password_hasher.hash("not-a-real-examora-account-password")


def hash_password(password: str) -> str:
    # Argon2 stores a salted, deliberately expensive hash rather than a recoverable password.
    return password_hasher.hash(password)


def verify_password(password: str, hashed_password: str | None) -> bool:
    candidate_hash = hashed_password or _dummy_password_hash
    try:
        return password_hasher.verify(candidate_hash, password) and hashed_password is not None
    except (InvalidHashError, VerificationError, VerifyMismatchError):
        return False


def create_access_token(user_id: UUID) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.jwt_access_token_minutes)
    # The browser receives this short-lived JWT only through the HttpOnly cookie.
    return jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": expires_at, "jti": str(uuid4()), "type": "access"},
        settings.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )


def decode_access_token(token: str) -> UUID:
    settings = get_settings()
    payload = jwt.decode(
        token,
        settings.jwt_secret_key.get_secret_value(),
        algorithms=["HS256"],
        options={"require": ["exp", "iat", "sub", "type"]},
    )
    if payload["type"] != "access":
        raise jwt.InvalidTokenError("Unexpected token type.")
    return UUID(payload["sub"])
