"""Dépendances partagées de l'application (construites au démarrage, injectables en test)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.auth.discord import DiscordClient
from nuzlol.db.session import make_engine, make_sessionmaker
from nuzlol.domain.runs import RunService
from nuzlol.engine import Ruleset
from nuzlol.realtime import RedisPublisher
from nuzlol.riot.client import RiotClient
from nuzlol.riot.ratelimit import RedisRateLimiter
from nuzlol.settings import Settings, get_settings


def load_default_ruleset(path: Path | None = None) -> Ruleset:
    """Ruleset par défaut du serveur ; à défaut de fichier, les valeurs par défaut du code."""
    file = path or get_settings().default_ruleset_file
    return Ruleset.from_file(file) if file.is_file() else Ruleset.default()


@dataclass
class Container:
    settings: Settings
    sessions: async_sessionmaker[AsyncSession]
    runs: RunService
    riot: RiotClient
    discord: DiscordClient
    redis: Redis | None = None
    default_ruleset: Ruleset = field(default_factory=load_default_ruleset)
    closers: list[Callable[[], Awaitable[object]]] = field(
        default_factory=list[Callable[[], Awaitable[object]]]
    )

    async def close(self) -> None:
        for close in reversed(self.closers):
            await close()


async def build_container(settings: Settings) -> Container:
    engine = make_engine(settings.database_url)
    sessions = make_sessionmaker(engine)
    redis = Redis.from_url(settings.redis_url)
    http = httpx.AsyncClient(timeout=httpx.Timeout(10.0))
    riot = RiotClient(
        http,
        settings.riot_api_key.get_secret_value(),
        platform=settings.riot_platform,
        region=settings.riot_region,
        limiter=RedisRateLimiter(redis),
    )
    discord = DiscordClient(
        http, settings.discord_client_id, settings.discord_client_secret.get_secret_value()
    )
    return Container(
        settings=settings,
        sessions=sessions,
        runs=RunService(sessions, RedisPublisher(redis)),
        riot=riot,
        discord=discord,
        redis=redis,
        default_ruleset=load_default_ruleset(settings.default_ruleset_file),
        closers=[engine.dispose, redis.aclose, http.aclose],
    )
