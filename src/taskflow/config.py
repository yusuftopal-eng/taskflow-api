from functools import lru_cache
from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_SECRET = "change-me-in-production-please-32chars"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="TASKFLOW_", extra="ignore")

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/taskflow"
    jwt_secret: str = Field(default=_DEFAULT_SECRET, min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    cors_origins: list[str] = []
    log_level: str = "INFO"
    environment: str = "development"

    @model_validator(mode="after")
    def _no_default_secret_in_production(self) -> Self:
        if self.environment == "production" and self.jwt_secret == _DEFAULT_SECRET:
            raise ValueError("TASKFLOW_JWT_SECRET must be set in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
