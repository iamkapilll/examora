from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str
    jwt_secret_key: SecretStr
    jwt_access_token_minutes: int = 30
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    # Dedicated key material for biometric template encryption. Required in
    # production; local development falls back to JWT_SECRET_KEY with a warning.
    biometric_encryption_key: SecretStr | None = None
    websocket_allowed_origins: str = "http://localhost:3001,http://127.0.0.1:3001"

    @field_validator("database_url")
    @classmethod
    def require_supported_database(cls, value: str) -> str:
        if not value.startswith(("postgresql://", "postgresql+psycopg://", "sqlite://", "sqlite+")):
            raise ValueError("DATABASE_URL must use PostgreSQL with Psycopg 3 or SQLite.")
        return value

    @field_validator("jwt_secret_key")
    @classmethod
    def require_a_real_jwt_secret(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        if len(secret) < 32 or "replace_" in secret.lower():
            raise ValueError(
                "JWT_SECRET_KEY must be a non-placeholder value of at least 32 characters."
            )
        return value

    @field_validator("jwt_access_token_minutes")
    @classmethod
    def require_positive_token_lifetime(cls, value: int) -> int:
        if value < 1:
            raise ValueError("JWT_ACCESS_TOKEN_MINUTES must be positive.")
        return value

    @field_validator("biometric_encryption_key")
    @classmethod
    def require_strong_biometric_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < 32:
            raise ValueError("BIOMETRIC_ENCRYPTION_KEY must be at least 32 characters.")
        return value

    @field_validator("websocket_allowed_origins")
    @classmethod
    def validate_websocket_origins(cls, value: str) -> str:
        origins = [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        if not origins or any(
            origin == "*" or not origin.startswith(("http://", "https://")) for origin in origins
        ):
            raise ValueError(
                "WEBSOCKET_ALLOWED_ORIGINS must list explicit HTTP(S) origins separated by commas."
            )
        return ",".join(dict.fromkeys(origins))

    @model_validator(mode="after")
    def require_secure_production_cookies(self) -> "Settings":
        if self.app_env == "production" and not self.cookie_secure:
            raise ValueError("COOKIE_SECURE must be enabled in production.")
        if self.cookie_samesite == "none" and not self.cookie_secure:
            raise ValueError("COOKIE_SECURE must be enabled when COOKIE_SAMESITE is none.")
        if self.app_env == "production" and self.biometric_encryption_key is None:
            raise ValueError(
                "BIOMETRIC_ENCRYPTION_KEY must be set in production for biometric data at rest."
            )
        if self.app_env == "production" and any(
            "localhost" in origin or "127.0.0.1" in origin
            for origin in self.websocket_allowed_origins.split(",")
        ):
            raise ValueError(
                "Production WEBSOCKET_ALLOWED_ORIGINS must use the deployed frontend origin."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
