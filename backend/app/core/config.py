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

    @model_validator(mode="after")
    def require_secure_production_cookies(self) -> "Settings":
        if self.app_env == "production" and not self.cookie_secure:
            raise ValueError("COOKIE_SECURE must be enabled in production.")
        if self.cookie_samesite == "none" and not self.cookie_secure:
            raise ValueError("COOKIE_SECURE must be enabled when COOKIE_SAMESITE is none.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
