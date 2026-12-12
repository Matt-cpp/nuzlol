"""Rate limiting de l'API Riot, partagé entre processus (api, worker) via Redis.

Riot applique des fenêtres fixes, ouvertes à la première requête : une limite d'application
(`X-App-Rate-Limit: 20:1,100:120`) et une limite par méthode (`X-Method-Rate-Limit`), toutes
deux par route (`euw1`, `europe`…). On compte de la même façon : un compteur Redis par
fenêtre, qui expire avec elle. Les limites réelles sont lues dans les headers de chaque
réponse. Passer d'une clé de développement à une clé de production ne demande donc aucun
changement de code.

Priorités : les tâches de fond n'utilisent qu'une partie de chaque limite, pour garder de la
marge aux actions de l'utilisateur (vérification de compte, saisie…).
"""

from __future__ import annotations

import asyncio
import math
import random
import time
from dataclasses import dataclass
from enum import IntEnum
from typing import Any, Protocol, cast

from redis.asyncio import Redis


class Priority(IntEnum):
    INTERACTIVE = 0
    INGEST = 1
    BACKGROUND = 2


SHARE = {Priority.INTERACTIVE: 1.0, Priority.INGEST: 0.9, Priority.BACKGROUND: 0.7}
WINDOW_MARGIN_MS = 500  # décalage possible entre nos fenêtres et celles de Riot

# Clé de développement : 20 requêtes/s et 100 requêtes/2 min. Utilisé avant la 1re réponse.
DEV_KEY_APP_LIMITS = "20:1,100:120"


class RiotRateLimited(Exception):
    """Attente plus longue que le délai accordé à l'appelant."""


@dataclass(frozen=True)
class Limit:
    count: int
    window_s: int


def parse_limits(header: str | None) -> list[Limit]:
    """`"20:1,100:120"` → `[Limit(20, 1), Limit(100, 120)]` (entrées invalides ignorées)."""
    limits: list[Limit] = []
    for part in (header or "").split(","):
        count, _, window = part.strip().partition(":")
        if count.isdigit() and window.isdigit() and int(count) > 0 and int(window) > 0:
            limits.append(Limit(int(count), int(window)))
    return limits


def effective(limit: Limit, priority: Priority) -> int:
    return max(1, math.floor(limit.count * SHARE[priority]))


class RateLimiter(Protocol):
    async def acquire(
        self, route: str, method: str, priority: Priority, timeout: float | None = None
    ) -> None: ...

    async def update_limits(
        self, route: str, method: str, app_header: str | None, method_header: str | None
    ) -> None: ...

    async def block(self, route: str, method: str | None, seconds: float) -> None: ...


class NoopRateLimiter:
    """Aucune limite (tests, scripts ponctuels)."""

    async def acquire(
        self, route: str, method: str, priority: Priority, timeout: float | None = None
    ) -> None:
        return None

    async def update_limits(
        self, route: str, method: str, app_header: str | None, method_header: str | None
    ) -> None:
        return None

    async def block(self, route: str, method: str | None, seconds: float) -> None:
        return None


# KEYS[1], KEYS[2] : blocages (429) application / méthode ; KEYS[3..] : compteurs.
# ARGV : (limite, fenêtre en ms) pour chaque compteur. Renvoie 0 (accordé) ou l'attente en ms.
_ACQUIRE = """
for b = 1, 2 do
  local ttl = redis.call('PTTL', KEYS[b])
  if ttl > 0 then return ttl end
end
local n = #KEYS - 2
for i = 1, n do
  local current = tonumber(redis.call('GET', KEYS[i + 2]) or '0')
  if current >= tonumber(ARGV[2 * i - 1]) then
    local ttl = redis.call('PTTL', KEYS[i + 2])
    if ttl < 0 then ttl = tonumber(ARGV[2 * i]) end
    return ttl
  end
end
for i = 1, n do
  if redis.call('INCR', KEYS[i + 2]) == 1 then
    redis.call('PEXPIRE', KEYS[i + 2], tonumber(ARGV[2 * i]))
  end
end
return 0
"""


class RedisRateLimiter:
    def __init__(self, redis: Redis, prefix: str = "rl") -> None:
        self._redis = redis
        self._prefix = prefix
        self._script = redis.register_script(_ACQUIRE)

    def _key(self, *parts: str) -> str:
        return ":".join((self._prefix, *parts))

    async def _limits(self, route: str, method: str) -> tuple[list[Limit], list[Limit]]:
        app, meth = await self._redis.hmget(self._key("limits", route), ["app", f"m:{method}"])
        app_limits = parse_limits(_text(app)) or parse_limits(DEV_KEY_APP_LIMITS)
        return app_limits, parse_limits(_text(meth))

    async def try_acquire(self, route: str, method: str, priority: Priority) -> float:
        """Prend un jeton si possible. Renvoie 0, ou le nombre de secondes à attendre."""
        app_limits, method_limits = await self._limits(route, method)
        keys = [self._key("block", route, "app"), self._key("block", route, "m", method)]
        args: list[int] = []
        for scope, limits in (("app", app_limits), (f"m:{method}", method_limits)):
            for limit in limits:
                keys.append(self._key("count", route, scope, str(limit.window_s)))
                args += [effective(limit, priority), limit.window_s * 1000 + WINDOW_MARGIN_MS]
        result: Any = await cast(Any, self._script(keys=keys, args=args))
        wait_ms = int(result)
        return wait_ms / 1000

    async def acquire(
        self, route: str, method: str, priority: Priority, timeout: float | None = None
    ) -> None:
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            wait = await self.try_acquire(route, method, priority)
            if wait <= 0:
                return
            if deadline is not None and time.monotonic() + wait > deadline:
                raise RiotRateLimited(
                    f"Quota Riot atteint ({route} {method}), attente {wait:.1f} s"
                )
            await asyncio.sleep(wait + random.uniform(0, 0.05))

    async def update_limits(
        self, route: str, method: str, app_header: str | None, method_header: str | None
    ) -> None:
        mapping = {k: v for k, v in (("app", app_header), (f"m:{method}", method_header)) if v}
        if mapping:
            await cast(
                Any, self._redis.hset(self._key("limits", route), mapping=cast(Any, mapping))
            )

    async def block(self, route: str, method: str | None, seconds: float) -> None:
        """Bloque la route (ou la méthode) après un 429, pour tous les processus."""
        scope = ("block", route, "app") if method is None else ("block", route, "m", method)
        await self._redis.set(self._key(*scope), "1", px=max(1, int(seconds * 1000)))


def _text(value: bytes | str | None) -> str | None:
    if isinstance(value, bytes):
        return value.decode()
    return value
