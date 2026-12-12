"""Temps réel : diffusion par Redis pub/sub, flux SSE pour les navigateurs.

L'API et le worker publient sur le canal `run:<id>` après chaque commit. Chaque navigateur
membre de la run a un flux SSE (`GET /api/runs/{id}/live`) abonné à ce canal. Les messages
sont des notifications : le client recharge ce qui a changé (la vue de la run, ou le flux
d'effets à partir du dernier `seq` connu), donc un message perdu ne désynchronise rien.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from typing import Any, cast

from redis.asyncio import Redis

from nuzlol.engine.effects import EffectBase

HEARTBEAT_SECONDS = 20.0


def channel(run_id: uuid.UUID) -> str:
    return f"run:{run_id}"


class RedisPublisher:
    """Implémente `EffectPublisher` (domaine) et les notifications de présence (worker)."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def _send(self, run_id: uuid.UUID, message: dict[str, Any]) -> None:
        await cast(Any, self._redis.publish(channel(run_id), json.dumps(message)))

    async def published(self, run_id: uuid.UUID, seq: int, effects: Sequence[EffectBase]) -> None:
        await self._send(
            run_id,
            {
                "kind": "effects",
                "seq": seq,
                "effects": [e.model_dump(mode="json") for e in effects],
            },
        )

    async def rebuilt(self, run_id: uuid.UUID) -> None:
        await self._send(run_id, {"kind": "rebuilt"})

    async def presence(self, run_id: uuid.UUID) -> None:
        """Un membre a commencé ou fini une partie (statut « en partie »)."""
        await self._send(run_id, {"kind": "presence"})


def sse(event: str, data: object) -> str:
    return f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


async def run_event_stream(
    redis: Redis,
    run_id: uuid.UUID,
    still_allowed: Callable[[], Awaitable[bool]],
    heartbeat: float = HEARTBEAT_SECONDS,
) -> AsyncGenerator[str]:
    """Flux SSE d'une run. Les droits sont revérifiés à chaque battement de cœur : un membre
    retiré perd son flux au plus tard après `heartbeat` secondes."""
    pubsub = redis.pubsub()
    await pubsub.subscribe(channel(run_id))
    try:
        yield sse("ready", {"run_id": str(run_id)})
        loop = asyncio.get_running_loop()
        deadline = loop.time() + heartbeat
        while True:
            remaining = max(deadline - loop.time(), 0.0)
            message = cast(
                dict[str, Any] | None,
                await pubsub.get_message(ignore_subscribe_messages=True, timeout=remaining),
            )
            if message is None:
                # None aussi quand redis-py consomme un message d'abonnement : on n'émet le
                # battement de cœur qu'une fois le délai réellement écoulé.
                if loop.time() < deadline:
                    continue
                deadline = loop.time() + heartbeat
                if not await still_allowed():
                    yield sse("closed", {"reason": "forbidden"})
                    return
                yield ": ping\n\n"
                continue
            raw: object = message.get("data")
            text = raw.decode() if isinstance(raw, bytes) else str(raw)
            data = json.loads(text)
            yield sse(str(data.get("kind", "message")), data)
    except asyncio.CancelledError:
        raise
    finally:
        await pubsub.unsubscribe(channel(run_id))
        await pubsub.aclose()
