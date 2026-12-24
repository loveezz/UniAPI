"""Настройки запуска."""

import secrets

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Параметры окружения и подключения."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite+aiosqlite:///uniapi.db"
    secret_key: str = Field(
        default_factory=lambda: secrets.token_urlsafe(48), min_length=32
    )
    debug: bool = False
    cookie_secure: bool = False
    db_pool_size: int = 5
    db_max_overflow: int = 10


settings = Settings()
