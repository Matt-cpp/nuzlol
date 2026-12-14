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
- Pause : une partie commencée pendant une pause du joueur (`domain.pauses`) n'est ni
  détectée ni comptée. Une partie déjà détectée qui s'avère commencée en pause est annulée.
"""

from __future__ import annotations

import contextlib
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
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
from nuzlol.domain.pauses import paused_at
from nuzlol.domain.runs import RunService
from nuzlol.engine import AlreadyProcessed, RuleViolation
from nuzlol.engine.events import GameCancelled, GameDetected
from nuzlol.engine.state import RunStatus
from nuzlol.riot.client import ActiveGame, RiotAuthError, RiotClient, RiotError, RiotForbidden
from nuzlol.riot.parsing import MatchParseError, parse_player_game, trim_timeline
from nuzlol.riot.ratelimit import Priority, RiotRateLimited

log = logging.getLogger(__name__)

# Mesuré : match-v5 publie match et timeline dès que spectator ne voit plus la partie.
# Un match en retard est simplement retenté (`retry_delay`).
FIRST_INGEST_DELAY = timedelta(seconds=15)
MAX_ATTEMPTS = 12  # ≈ 2 h 30 de tentatives au total
RECONCILE_LOOKBACK = timedelta(days=2)
UNKNOWN_CHAMPION = 0  # `LiveGame.champion_key` quand spectator masque le joueur


def _spectator_start(game: ActiveGame, now: datetime) -> datetime:
    """Début de la partie selon spectator ; `now` tant qu'il est inconnu (écran de chargement)."""
    if game.game_start_time > 0:
        return datetime.fromtimestamp(game.game_start_time / 1000, UTC)
    return now


def retry_delay(attempts: int) -> timedelta:
    return timedelta(seconds=min(60 * 2 ** max(attempts - 1, 0), 900))


class PresencePublisher(Protocol):
    async def presence(self, run_id: uuid.UUID) -> None: ...


@dataclass(frozen=True)
class SyncReport:
    """Résultat d'une synchronisation manuelle d'un compte."""

    in_game: bool
    processed: int  # parties traitées tout de suite
    waiting: int  # parties terminées que match-v5 ne publie pas encore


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
        interactive: bool = False,
    ) -> None:
        """`interactive` : appels Riot prioritaires et bornés dans le temps (synchronisation
        demandée depuis l'interface) au lieu des priorités de fond du worker."""
        self._publisher = publisher
        self._interactive = interactive
        self._sessions = sessions
        self._riot = riot
        self._runs = runs
        self._clock = clock
        self._first_delay = first_delay

    # --- Comptes suivis ---------------------------------------------------------------------

    def _priority(self, default: Priority) -> Priority:
        return Priority.INTERACTIVE if self._interactive else default

    async def tracked_accounts(self, run_id: uuid.UUID | None = None) -> list[TrackedAccount]:
        """Comptes Riot vérifiés des joueurs dont la run active est en cours (et non éliminés),
        éventuellement limités à une run."""
        query = (
            select(RiotAccount, Run)
            .join(User, User.id == RiotAccount.user_id)
            .join(Run, Run.id == User.active_run_id)
            .join(RunMember, (RunMember.run_id == Run.id) & (RunMember.user_id == User.id))
            .where(Run.status == RunStatus.ACTIVE, RunMember.eliminated.is_(False))
            .order_by(RiotAccount.created_at)
        )
        if run_id is not None:
            query = query.where(Run.id == run_id)
        async with self._sessions() as session:
            rows = await session.execute(query)
            return [
                TrackedAccount(a.id, a.puuid, a.user_id, run.id, run.started_at) for a, run in rows
            ]

    # --- Détection ----------------------------------------------------------------------------

    async def poll(self, account: TrackedAccount) -> bool:
        """Une interrogation spectator. Renvoie True si le joueur est en partie."""
        game = await self._riot.active_game(account.puuid, self._priority(Priority.BACKGROUND))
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
                elif await paused_at(
                    session, account.run_id, account.user_id, _spectator_start(game, now)
                ):
                    pass  # commencée pendant une pause : ni suivie ni comptée
                else:
                    # Joueur anonymisé par spectator (PUUID absent) : on suit quand même la
                    # partie pour voir sa fin ; son type sera déterminé à l'ingestion.
                    session.add(
                        LiveGame(
                            riot_account_id=account.account_id,
                            match_id=current,
                            run_id=account.run_id,
                            champion_key=champion or UNKNOWN_CHAMPION,
                            queue_id=game.queue_id,
                            detected_at=now,
                        )
                    )
                    presence_changed.add(account.run_id)
                    if champion is not None:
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
            account.puuid,
            start_time=int(since.timestamp()),
            count=20,
            priority=self._priority(Priority.BACKGROUND),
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

    async def sync(self, account: TrackedAccount) -> SyncReport:
        """Synchronisation demandée par un joueur : clôt la partie si elle est finie, rattrape
        les parties manquées, puis traite tout de suite les parties en attente du compte sans
        attendre leur échéance. Un match pas encore publié reste en attente sans consommer
        les tentatives du worker."""
        in_game = await self.poll(account)
        await self.reconcile(account)
        async with self._sessions() as session:
            job_ids = list(
                await session.scalars(
                    select(IngestJob.id)
                    .where(
                        IngestJob.puuid == account.puuid, IngestJob.status == IngestStatus.PENDING
                    )
                    .order_by(IngestJob.next_attempt_at, IngestJob.id)
                    .limit(20)
                )
            )
        processed = waiting = 0
        for job_id in job_ids:
            async with self._sessions.begin() as session:
                job = await session.scalar(
                    select(IngestJob)
                    .where(IngestJob.id == job_id, IngestJob.status == IngestStatus.PENDING)
                    .with_for_update(skip_locked=True)
                )
                if job is None:  # pris entre-temps par le worker
                    continue
                job.status = IngestStatus.RUNNING
            if await self.ingest(job_id, manual=True):
                processed += 1
            else:
                waiting += 1
        return SyncReport(in_game=in_game, processed=processed, waiting=waiting)

    async def ingest(self, job_id: int, *, manual: bool = False) -> bool:
        """Traite un job « en cours ». Renvoie False s'il est remis en attente (match pas encore
        publié, Riot indisponible). Une tentative `manual` ne compte pas dans `MAX_ATTEMPTS`.
        Quoi qu'il arrive, le job ne reste pas bloqué « en cours »."""
        try:
            return await self._ingest(job_id, manual)
        except BaseException as exc:
            with contextlib.suppress(Exception):
                await self._release(job_id, type(exc).__name__)
            raise

    async def _ingest(self, job_id: int, manual: bool) -> bool:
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
            return True
        match: dict[str, Any] | None = None
        timeline: dict[str, Any] | None = None
        error = "not_yet"
        try:
            match = await self._cached(
                f"match:{match_id}",
                lambda: self._riot.match(match_id, self._priority(Priority.INGEST)),
            )
            if match is not None:
                timeline = await self._cached(
                    f"timeline:{match_id}", self._timeline_fetcher(match_id)
                )
        except RiotAuthError:
            await self._finish(job_id, IngestStatus.PENDING, "riot_key_invalid", retry=False)
            raise
        except RiotForbidden:
            # Riot ne servira jamais ce match : abandon immédiat, la partie est annulée.
            await self._retry_or_fail(
                job_id, MAX_ATTEMPTS, run.id, user_id, match_id, "riot_forbidden"
            )
            return True
        except (RiotError, RiotRateLimited) as exc:
            error = str(exc)
        if match is None or timeline is None:
            if manual:
                await self._finish(job_id, IngestStatus.PENDING, error)
            else:
                await self._retry_or_fail(job_id, attempts, run.id, user_id, match_id, error)
            return False
        try:
            game = parse_player_game(match, timeline, puuid)
        except MatchParseError as exc:
            await self._finish(job_id, IngestStatus.FAILED, str(exc))
            return True
        if run.started_at is not None and game.started_at < run.started_at:
            await self._finish(job_id, IngestStatus.DONE, "before_run")
            return True
        async with self._sessions() as session:
            paused = await paused_at(session, run.id, user_id, game.started_at)
        if paused:
            await self._cancel_pending(run.id, user_id, match_id, "paused")
            await self._finish(job_id, IngestStatus.DONE, "paused")
            return True
        try:
            await self._runs.submit(run.id, game.to_event(str(user_id)), occurred_at=game.ended_at)
            outcome = None
        except AlreadyProcessed:
            outcome = "already_processed"
        except RuleViolation as exc:
            outcome = exc.code
        await self._finish(job_id, IngestStatus.DONE, outcome)
        return True

    async def _release(self, job_id: int, error: str) -> None:
        """Remet en attente un job resté « en cours » après une erreur inattendue."""
        async with self._sessions.begin() as session:
            await session.execute(
                update(IngestJob)
                .where(IngestJob.id == job_id, IngestJob.status == IngestStatus.RUNNING)
                .values(status=IngestStatus.PENDING, last_error=error[:200])
            )

    def _timeline_fetcher(self, match_id: str) -> Callable[[], Awaitable[Any]]:
        async def fetch() -> Any:
            data: Any = await self._riot.timeline(match_id, self._priority(Priority.INGEST))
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
        await self._cancel_pending(run_id, user_id, match_id, "match_not_found")

    async def _cancel_pending(
        self, run_id: uuid.UUID, user_id: uuid.UUID, match_id: str, reason: str
    ) -> None:
        """Annule la partie si elle est en attente dans le moteur (détectée, jamais comptée)."""
        state, _ = await self._runs.load(run_id)
        member = state.members.get(str(user_id))
        if member is not None and match_id in member.pending:
            with contextlib.suppress(RuleViolation):
                await self._runs.submit(
                    run_id, GameCancelled(member_id=str(user_id), match_id=match_id, reason=reason)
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
