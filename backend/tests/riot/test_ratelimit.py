from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError

from nuzlol.riot.ratelimit import (
    Limit,
    Priority,
    RedisRateLimiter,
    RiotRateLimited,
    effective,
    parse_limits,
)


def test_parse_limits() -> None:
    assert parse_limits("20:1,100:120") == [Limit(20, 1), Limit(100, 120)]
    assert parse_limits(" 500:10 ") == [Limit(500, 10)]
    assert parse_limits(None) == parse_limits("") == parse_limits("abc,0:1,5:x") == []


def test_background_tasks_leave_headroom() -> None:
    limit = Limit(100, 120)
    assert effective(limit, Priority.INTERACTIVE) == 100
    assert effective(limit, Priority.INGEST) == 90
    assert effective(limit, Priority.BACKGROUND) == 70
    assert effective(Limit(1, 1), Priority.BACKGROUND) == 1


@pytest.fixture
async def redis() -> AsyncIterator[Redis]:
    client = Redis.from_url(os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15"))
    try:
        await client.ping()
    except (RedisConnectionError, OSError) as exc:
        await client.aclose()
        if os.environ.get("REQUIRE_DB") == "1":
            raise
        pytest.skip(f"Redis indisponible ({exc})")
    await client.flushdb()
    yield client
    await client.flushdb()
    await client.aclose()


@pytest.mark.redis
async def test_counts_up_to_the_learned_limit(redis: Redis) -> None:
    limiter = RedisRateLimiter(redis)
    await limiter.update_limits("euw1", "spectator", "3:10", None)
    waits = [await limiter.try_acquire("euw1", "spectator", Priority.INTERACTIVE) for _ in range(4)]
    assert waits[:3] == [0, 0, 0]
    assert 9 < waits[3] <= 10.5


@pytest.mark.redis
async def test_default_limits_are_the_dev_key_ones(redis: Redis) -> None:
    limiter = RedisRateLimiter(redis)
    waits = [await limiter.try_acquire("euw1", "m", Priority.INTERACTIVE) for _ in range(21)]
    assert waits.count(0) == 20  # 20 requêtes par seconde


@pytest.mark.redis
async def test_background_stops_early_but_interactive_can_continue(redis: Redis) -> None:
    limiter = RedisRateLimiter(redis)
    await limiter.update_limits("europe", "match", "10:60", None)
    background = [
        await limiter.try_acquire("europe", "match", Priority.BACKGROUND) for _ in range(8)
    ]
    assert background.count(0) == 7
    assert await limiter.try_acquire("europe", "match", Priority.INTERACTIVE) == 0


@pytest.mark.redis
async def test_method_limits_and_routes_are_separate(redis: Redis) -> None:
    limiter = RedisRateLimiter(redis)
    await limiter.update_limits("europe", "timeline", "100:10", "1:10")
    assert await limiter.try_acquire("europe", "timeline", Priority.INGEST) == 0
    assert await limiter.try_acquire("europe", "timeline", Priority.INGEST) > 0
    assert await limiter.try_acquire("europe", "match", Priority.INGEST) == 0
    assert await limiter.try_acquire("euw1", "timeline", Priority.INGEST) == 0


@pytest.mark.redis
async def test_block_after_429_applies_to_every_process(redis: Redis) -> None:
    first, second = RedisRateLimiter(redis), RedisRateLimiter(redis)
    await first.block("euw1", None, 5)
    assert 4 < await second.try_acquire("euw1", "summoner", Priority.INTERACTIVE) <= 5
    await first.block("europe", "match", 3)
    assert await second.try_acquire("europe", "account", Priority.INTERACTIVE) == 0
    assert await second.try_acquire("europe", "match", Priority.INTERACTIVE) > 0


@pytest.mark.redis
async def test_acquire_gives_up_after_timeout(redis: Redis) -> None:
    limiter = RedisRateLimiter(redis)
    await limiter.block("euw1", None, 30)
    with pytest.raises(RiotRateLimited):
        await limiter.acquire("euw1", "summoner", Priority.INTERACTIVE, timeout=1)
