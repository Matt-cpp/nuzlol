"""Suivi des parties : détection (spectator), ingestion (match-v5 + timeline), rattrapage.

Toutes les opérations sont des méthodes unitaires, testables sans boucle ni horloge réelle.
La boucle qui les cadence est dans `worker.loop`.

- `poll` : une interrogation spectator pour un compte. Nouvelle partie : `LiveGame` (avec
  la run ciblée, figée) et `GameDetected` (type de partie figé par le moteur). Partie
  terminée : création d'un job d'ingestion.
- `reconcile` : rattrape les parties que spectator n'a pas vues (match-v5 `/ids`).
- `ingest` : récupère match et timeline (mis en cache, un match terminé ne change plus),
  en déduit le résultat et les kills, puis soumet `GameFinished`. Idempotent : un même match
  n'est appliqué qu'une fois (contrainte unique du job + `AlreadyProcessed` du moteur).
"""

from __future__ import annotations

import contextlib
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol, cast

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.db.base import utcnow
from nuzlol.db.models import (
    IngestJob,
    IngestStatus,
    LiveGame,
    RiotAccount,
    RiotCache,
    Run,
    RunMember,
    User,
)
from nuzlol.domain.runs import RunService
from nuzlol.engine import AlreadyProcessed, RuleViolation
from nuzlol.engine.events import GameCancelled, GameDetected
from nuzlol.engine.state import RunStatus
from nuzlol.riot.client import RiotAuthError, RiotClient, RiotError
from nuzlol.riot.parsing import MatchParseError, parse_player_game, trim_timeline

log = logging.getLogger(__name__)

FIRST_INGEST_DELAY = timedelta(seconds=60)  # match-v5 publie la partie après quelques minutes
MAX_ATTEMPTS = 12  # ≈ 2 h 30 de tentatives au total
RECONCILE_LOOKBACK = timedelta(days=2)


def retry_delay(attempts: int) -> timedelta:
    return timedelta(seconds=min(60 * 2 ** max(attempts - 1, 0), 900))


class PresencePublisher(Protocol):
    async def presence(self, run_id: uuid.UUID) -> None: ...


@dataclass(frozen=True)
class TrackedAccount:
    account_id: uuid.UUID
    puuid: str
    user_id: uuid.UUID
    run_id: uuid.UUID
    run_started_at: datetime | None


class Tracker:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        riot: RiotClient,
        runs: RunService,
        clock: Callable[[], datetime] = utcnow,
        first_delay: timedelta = FIRST_INGEST_DELAY,
        publisher: PresencePublisher | None = None,
    ) -> None:
        self._publisher = publisher
        self._sessions = sessions
        self._riot = riot
        self._runs = runs
        self._clock = clock
        self._first_delay = first_delay

    # --- Comptes suivis ---------------------------------------------------------------------

    async def tracked_accounts(self) -> list[TrackedAccount]:
        """Comptes Riot vérifiés des joueurs dont la run active est en cours (et non éliminés)."""
        async with self._sessions() as session:
            rows = await session.execute(
                select(RiotAccount, Run)
                .join(User, User.id == RiotAccount.user_id)
                .join(Run, Run.id == User.active_run_id)
                .join(RunMember, (RunMember.run_id == Run.id) & (RunMember.user_id == User.id))
                .where(Run.status == RunStatus.ACTIVE, RunMember.eliminated.is_(False))
                .order_by(RiotAccount.created_at)
            )
            return [
                TrackedAccount(a.id, a.puuid, a.user_id, run.id, run.started_at) for a, run in rows
            ]

    # --- Détection ----------------------------------------------------------------------------

    async def poll(self, account: TrackedAccount) -> bool:
        """Une interrogation spectator. Renvoie True si le joueur est en partie."""
        game = await self._riot.active_game(account.puuid)
        now = self._clock()
        current = game.match_id if game else None
        detected: GameDetected | None = None
        presence_changed: set[uuid.UUID] = set()
        async with self._sessions.begin() as session:
            open_games = await session.scalars(
                select(LiveGame).where(
                    LiveGame.riot_account_id == account.account_id, LiveGame.ended_at.is_(None)
                )
            )
            for live in open_games.all():
                if live.match_id != current:
                    live.ended_at = now
                    if live.run_id is not None:
                        presence_changed.add(live.run_id)
                    await self._enqueue(session, account.puuid, live.match_id, live.run_id)
            if game is not None and current is not None:
                champion = game.champion_of(account.puuid)
                existing = await session.get(LiveGame, (account.account_id, current))
                if existing is not None:
                    if existing.ended_at is not None and existing.run_id is not None:
                        presence_changed.add(existing.run_id)
                    existing.ended_at = None  # spectator a « clignoté » : même partie
                elif champion is not None:
                    session.add(
                        LiveGame(
                            riot_account_id=account.account_id,
                            match_id=current,
                            run_id=account.run_id,
                            champion_key=champion,
                            queue_id=game.queue_id,
                            detected_at=now,
                        )
                    )
                    presence_changed.add(account.run_id)
                    detected = GameDetected(
                        member_id=str(account.user_id),
                        match_id=current,
                        champion=champion,
                        queue_id=game.queue_id,
                    )
        if detected is not None:
            try:
                await self._runs.submit(account.run_id, detected, occurred_at=now)
            except RuleViolation as exc:
                log.info("Détection ignorée (%s) : %s", detected.match_id, exc.message)
        if self._publisher is not None:
            for run_id in presence_changed:
                await self._publisher.presence(run_id)
        return game is not None

    async def reconcile(self, account: TrackedAccount) -> int:
        """Crée un job pour chaque partie récente pas encore connue. Renvoie leur nombre."""
        since = self._clock() - RECONCILE_LOOKBACK
        if account.run_started_at is not None:
            since = max(since, account.run_started_at)
        match_ids = await self._riot.match_ids(
            account.puuid, start_time=int(since.timestamp()), count=20
        )
        created = 0
        async with self._sessions.begin() as session:
            # Riot renvoie les plus récentes d'abord ; on les traite dans l'ordre chronologique
            # (le rang des parties, donc leur type, en dépend).
            for i, match_id in enumerate(reversed(match_ids)):
                created += await self._enqueue(
                    session,
                    account.puuid,
                    match_id,
                    account.run_id,
                    delay=timedelta(microseconds=i),
                )
        return created

    async def _enqueue(
        self,
        session: AsyncSession,
        puuid: str,
        match_id: str,
        run_id: uuid.UUID | None,
        delay: timedelta | None = None,
    ) -> int:
        result = await session.execute(
            insert(IngestJob)
            .values(
                puuid=puuid,
                match_id=match_id,
                run_id=run_id,
                status=IngestStatus.PENDING,
                next_attempt_at=self._clock() + (self._first_delay if delay is None else delay),
            )
            .on_conflict_do_nothing(index_elements=[IngestJob.puuid, IngestJob.match_id])
            .returning(IngestJob.id)
        )
        return 1 if result.scalar() is not None else 0

    # --- Ingestion ------------------------------------------------------------------------------

    async def recover_interrupted(self) -> None:
        """Au démarrage : les jobs restés « en cours » (arrêt brutal) repartent."""
        async with self._sessions.begin() as session:
            await session.execute(
                update(IngestJob)
                .where(IngestJob.status == IngestStatus.RUNNING)
                .values(status=IngestStatus.PENDING)
            )

    async def process_due(self, limit: int = 10) -> int:
        """Traite jusqu'à `limit` jobs arrivés à échéance. Renvoie le nombre traité."""
        processed = 0
        while processed < limit:
            async with self._sessions.begin() as session:
                job = await session.scalar(
                    select(IngestJob)
                    .where(
                        IngestJob.status == IngestStatus.PENDING,
                        IngestJob.next_attempt_at <= self._clock(),
                    )
                    .order_by(IngestJob.next_attempt_at, IngestJob.id)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
                if job is None:
                    return processed
                job.status = IngestStatus.RUNNING
                job_id = job.id
            await self.ingest(job_id)
            processed += 1
        return processed

    async def ingest(self, job_id: int) -> None:
        async with self._sessions() as session:
            job = await session.get(IngestJob, job_id)
            assert job is not None
            puuid, match_id, run_id, attempts = job.puuid, job.match_id, job.run_id, job.attempts
            user_id = await session.scalar(
                select(RiotAccount.user_id).where(RiotAccount.puuid == puuid)
            )
            run = await session.get(Run, run_id) if run_id else None
        if run is None or user_id is None:
            await self._finish(job_id, IngestStatus.DONE, "no_run" if run is None else "unlinked")
            return
        try:
            match = await self._cached(f"match:{match_id}", lambda: self._riot.match(match_id))
            timeline = (
                await self._cached(f"timeline:{match_id}", self._timeline_fetcher(match_id))
                if match is not None
                else None
            )
        except RiotAuthError:
            await self._finish(job_id, IngestStatus.PENDING, "riot_key_invalid", retry=False)
            raise
        except RiotError as exc:
            await self._retry_or_fail(job_id, attempts, run.id, user_id, match_id, str(exc))
            return
        if match is None or timeline is None:
            await self._retry_or_fail(job_id, attempts, run.id, user_id, match_id, "not_yet")
            return
        try:
            game = parse_player_game(match, timeline, puuid)
        except MatchParseError as exc:
            await self._finish(job_id, IngestStatus.FAILED, str(exc))
            return
        if run.started_at is not None and game.started_at < run.started_at:
            await self._finish(job_id, IngestStatus.DONE, "before_run")
            return
        try:
            await self._runs.submit(run.id, game.to_event(str(user_id)), occurred_at=game.ended_at)
            outcome = None
        except AlreadyProcessed:
            outcome = "already_processed"
        except RuleViolation as exc:
            outcome = exc.code
        await self._finish(job_id, IngestStatus.DONE, outcome)

    def _timeline_fetcher(self, match_id: str) -> Callable[[], Awaitable[Any]]:
        async def fetch() -> Any:
            data: Any = await self._riot.timeline(match_id)
            return trim_timeline(cast(dict[str, Any], data)) if isinstance(data, dict) else data

        return fetch

    async def _cached(self, key: str, fetch: Callable[[], Awaitable[Any]]) -> dict[str, Any] | None:
        async with self._sessions() as session:
            cached = await session.get(RiotCache, key)
            if cached is not None:
                return cached.payload
        data: Any = await fetch()
        if not isinstance(data, dict):
            return None
        payload = cast(dict[str, Any], data)
        async with self._sessions.begin() as session:
            await session.execute(
                insert(RiotCache)
                .values(key=key, payload=payload, fetched_at=self._clock())
                .on_conflict_do_nothing(index_elements=[RiotCache.key])
            )
        return payload

    async def _retry_or_fail(
        self,
        job_id: int,
        attempts: int,
        run_id: uuid.UUID,
        user_id: uuid.UUID,
        match_id: str,
        error: str,
    ) -> None:
        if attempts + 1 < MAX_ATTEMPTS:
            await self._finish(job_id, IngestStatus.PENDING, error, retry=True)
            return
        await self._finish(job_id, IngestStatus.FAILED, error)
        state, _ = await self._runs.load(run_id)
        member = state.members.get(str(user_id))
        if member is not None and match_id in member.pending:
            with contextlib.suppress(RuleViolation):
                await self._runs.submit(
                    run_id,
                    GameCancelled(
                        member_id=str(user_id), match_id=match_id, reason="match_not_found"
                    ),
                )

    async def _finish(
        self, job_id: int, status: IngestStatus, error: str | None, *, retry: bool = False
    ) -> None:
        async with self._sessions.begin() as session:
            job = await session.get(IngestJob, job_id)
            assert job is not None
            job.status = status
            job.last_error = error
            if retry:
                job.attempts += 1
                job.next_attempt_at = self._clock() + retry_delay(job.attempts)
