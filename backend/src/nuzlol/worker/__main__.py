"""Worker de fond : `python -m nuzlol.worker` (processus séparé du serveur web)."""

from __future__ import annotations

import asyncio
import logging

import httpx
from redis.asyncio import Redis

from nuzlol.db.session import make_engine, make_sessionmaker
from nuzlol.domain.runs import RunService
from nuzlol.realtime import RedisPublisher
from nuzlol.riot.client import RiotClient
from nuzlol.riot.ratelimit import RedisRateLimiter
from nuzlol.settings import get_settings
from nuzlol.worker.loop import Worker
from nuzlol.worker.tracker import Tracker


async def main() -> None:
    settings = get_settings()
    engine = make_engine(settings.database_url)
    sessions = make_sessionmaker(engine)
    redis = Redis.from_url(settings.redis_url)
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as http:
        riot = RiotClient(
            http,
            settings.riot_api_key.get_secret_value(),
            platform=settings.riot_platform,
            region=settings.riot_region,
            limiter=RedisRateLimiter(redis),
        )
        publisher = RedisPublisher(redis)
        tracker = Tracker(sessions, riot, RunService(sessions, publisher), publisher=publisher)
        try:
            await Worker(tracker, http, sessions).run()
        finally:
            await redis.aclose()
            await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
