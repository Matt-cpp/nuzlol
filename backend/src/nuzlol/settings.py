"""Configuration lue dans l'environnement (ou le fichier .env à la racine du dépôt)."""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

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
    # Dans l'environnement : liste séparée par des virgules (vide = inscriptions ouvertes).
    allowed_discord_ids: Annotated[list[str], NoDecode] = Field(default_factory=list[str])

    # Ruleset par défaut du serveur (YAML). Défaut : rulesets/default.yaml du dépôt.
    default_ruleset_file: Path = REPO_ROOT / "rulesets" / "default.yaml"

    public_url: str = "http://localhost:5173"
    # Connexion sans Discord (POST /api/auth/dev-login). Uniquement en développement local.
    dev_login: bool = False

    @field_validator("allowed_discord_ids", mode="before")
    @classmethod
    def _split_ids(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @property
    def public_origin(self) -> str:
        parts = urlsplit(self.public_url)
        return f"{parts.scheme}://{parts.netloc}"

    @property
    def secure_cookies(self) -> bool:
        return self.public_url.startswith("https://")


@cache
def get_settings() -> Settings:
    return Settings()
