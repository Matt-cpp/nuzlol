"""Temps réel : publication Redis et flux SSE (Redis réel)."""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from collections.abc import AsyncIterator

import pytest
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError

from nuzlol.engine.effects import MemberEliminated
from nuzlol.realtime import RedisPublisher, run_event_stream, sse

pytestmark = pytest.mark.redis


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
    yield client
    await client.aclose()


def parse(chunk: str) -> tuple[str, dict[str, object]]:
    lines = dict(line.split(": ", 1) for line in chunk.strip().splitlines())
    return lines["event"], json.loads(lines["data"])


async def allowed() -> bool:
    return True


async def test_published_effects_reach_the_stream(redis: Redis) -> None:
    run_id = uuid.uuid4()
    stream = run_event_stream(redis, run_id, allowed, heartbeat=5)
    assert parse(await anext(stream))[0] == "ready"
    publisher = RedisPublisher(redis)

    await publisher.published(run_id, 7, [MemberEliminated(member_id="m1")])
    event, data = parse(await asyncio.wait_for(anext(stream), 5))
    assert event == "effects"
    assert data["seq"] == 7
    assert data["effects"] == [{"type": "member_eliminated", "member_id": "m1"}]

    await publisher.presence(run_id)
    assert parse(await asyncio.wait_for(anext(stream), 5))[0] == "presence"
    await publisher.rebuilt(run_id)
    assert parse(await asyncio.wait_for(anext(stream), 5))[0] == "rebuilt"
    await stream.aclose()


async def test_other_runs_are_not_received(redis: Redis) -> None:
    mine, other = uuid.uuid4(), uuid.uuid4()
    stream = run_event_stream(redis, mine, allowed, heartbeat=0.3)
    await anext(stream)
    await RedisPublisher(redis).presence(other)
    assert await asyncio.wait_for(anext(stream), 5) == ": ping\n\n"
    await stream.aclose()


async def test_stream_closes_when_membership_is_lost(redis: Redis) -> None:
    async def revoked() -> bool:
        return False

    stream = run_event_stream(redis, uuid.uuid4(), revoked, heartbeat=0.2)
    await anext(stream)
    event, data = parse(await asyncio.wait_for(anext(stream), 5))
    assert (event, data) == ("closed", {"reason": "forbidden"})
    with pytest.raises(StopAsyncIteration):
        await anext(stream)


def test_sse_format() -> None:
    assert sse("x", {"a": 1}) == 'event: x\ndata: {"a":1}\n\n'
