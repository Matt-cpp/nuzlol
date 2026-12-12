"""Configuration lue dans l'environnement (ou le fichier .env à la racine du dépôt)."""

from __future__ import annotations

from functools import cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+asyncpg://nuzlol:nuzlol@localhost:5432/nuzlol"
    redis_url: str = "redis://localhost:6379/0"

    riot_api_key: SecretStr = SecretStr("")
    riot_platform: str = "euw1"
    riot_region: str = "europe"

    discord_client_id: str = ""
    discord_client_secret: SecretStr = SecretStr("")
    allowed_discord_ids: list[str] = Field(default_factory=list[str])

    public_url: str = "http://localhost:5173"
    session_secret: SecretStr = SecretStr("change-me")


@cache
def get_settings() -> Settings:
    return Settings()
