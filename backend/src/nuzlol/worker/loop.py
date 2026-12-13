"""Cadence du worker : polling spectator adaptatif, jobs d'ingestion, rattrapage, Data Dragon.

Intervalle de polling par compte :
- en partie : 60 s (on attend la fin) ;
- partie terminée depuis moins de 15 min : 45 s (une nouvelle partie est probable) ;
- sinon : 180 s.
Avec une clé de développement (100 requêtes / 2 min), cela permet de suivre une quinzaine de
comptes, tout en laissant de la marge pour l'ingestion. Le rate limiter fait le reste.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.riot.client import RiotAuthError, RiotError
from nuzlol.riot.ddragon import sync_champions
from nuzlol.worker.tracker import TrackedAccount, Tracker

log = logging.getLogger(__name__)

IN_GAME = 60.0
RECENT = 45.0
IDLE = 180.0
RECENT_WINDOW = 15 * 60.0
RECONCILE_EVERY = 10 * 60.0
REFRESH_EVERY = 60.0
JOBS_EVERY = 5.0
DDRAGON_EVERY = 6 * 3600.0
AUTH_PAUSE = 300.0


def next_poll_delay(in_game: bool, last_in_game: float | None, now: float) -> float:
    if in_game:
        return IN_GAME
    if last_in_game is not None and now - last_in_game < RECENT_WINDOW:
        return RECENT
    return IDLE


@dataclass
class _Schedule:
    account: TrackedAccount
    next_poll: float
    next_reconcile: float
    last_in_game: float | None = None


@dataclass
class Worker:
    tracker: Tracker
    http: httpx.AsyncClient
    sessions: async_sessionmaker[AsyncSession]
    clock: Callable[[], float] = time.monotonic
    paused_until: float = 0.0
    _schedule: dict[uuid.UUID, _Schedule] = field(default_factory=dict[uuid.UUID, _Schedule])
    _next_refresh: float = 0.0

    async def run(self) -> None:
        await self.tracker.recover_interrupted()
        async with asyncio.TaskGroup() as group:
            group.create_task(self._forever(self.poll_tick, 1.0))
            group.create_task(self._forever(self.jobs_tick, JOBS_EVERY))
            group.create_task(self._forever(self.ddragon_tick, DDRAGON_EVERY))

    async def _forever(self, tick: Callable[[], object], every: float) -> None:
        while True:
            if self.clock() >= self.paused_until:
                try:
                    await tick()  # type: ignore[misc]
                except RiotAuthError:
                    self.paused_until = self.clock() + AUTH_PAUSE
                    log.error(
                        "Clé Riot refusée : pause de %d s (renouveler RIOT_API_KEY)", AUTH_PAUSE
                    )
                except Exception:
                    log.exception("Erreur dans le worker")
            await asyncio.sleep(every)

    async def refresh_accounts(self) -> None:
        accounts = {a.account_id: a for a in await self.tracker.tracked_accounts()}
        now = self.clock()
        for account_id in list(self._schedule):
            if account_id not in accounts:
                del self._schedule[account_id]
        for account_id, account in accounts.items():
            entry = self._schedule.get(account_id)
            if entry is None:
                self._schedule[account_id] = _Schedule(account, now, now)
            else:
                entry.account = account  # la run active a pu changer
        self._next_refresh = now + REFRESH_EVERY

    async def poll_tick(self) -> None:
        if self.clock() >= self._next_refresh:
            await self.refresh_accounts()
        # Une erreur sur un compte ne bloque ni les autres comptes ni son prochain passage.
        for entry in list(self._schedule.values()):
            now = self.clock()
            if now >= entry.next_poll:
                try:
                    in_game = await self.tracker.poll(entry.account)
                except RiotAuthError:
                    raise
                except RiotError as exc:
                    log.warning("Spectator indisponible : %s", exc)
                    in_game = False
                except Exception:
                    log.exception("Échec du suivi du compte %s", entry.account.account_id)
                    in_game = False
                if in_game:
                    entry.last_in_game = now
                entry.next_poll = now + next_poll_delay(in_game, entry.last_in_game, now)
            if now >= entry.next_reconcile:
                entry.next_reconcile = now + RECONCILE_EVERY
                try:
                    created = await self.tracker.reconcile(entry.account)
                except RiotAuthError:
                    raise
                except Exception:
                    log.exception("Échec du rattrapage du compte %s", entry.account.account_id)
                    entry.next_reconcile = now + RECENT  # nouvel essai bientôt
                    continue
                if created:
                    log.info("Rattrapage : %d partie(s) à traiter", created)

    async def jobs_tick(self) -> None:
        await self.tracker.process_due()

    async def ddragon_tick(self) -> None:
        version, changed = await sync_champions(self.http, self.sessions)
        if changed:
            log.info("Champions mis à jour (Data Dragon %s)", version)
