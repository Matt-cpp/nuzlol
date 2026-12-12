"""Service applicatif des runs : seul point d'écriture d'une run.

Chaque opération se fait dans une transaction qui verrouille la ligne `runs`
(`SELECT … FOR UPDATE`). Les écritures de l'API et du worker sont donc sérialisées par run.
Dans cette transaction : l'événement est soumis au moteur, ajouté au journal, puis l'instantané
d'état et les projections sont mis à jour. Les effets sont diffusés après le commit.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.db.base import utcnow
from nuzlol.db.models import (
    Champion,
    MemberRole,
    Run,
    RunEvent,
    RunEventCorrection,
    RunMember,
    User,
)
from nuzlol.domain import projections
from nuzlol.domain.publisher import EffectPublisher, NullPublisher
from nuzlol.engine import Rng, Ruleset, RuleViolation, RunKind, RunState, process
from nuzlol.engine.effects import EffectBase
from nuzlol.engine.events import (
    Event,
    EventBase,
    GameEventBase,
    MemberJoined,
    RunStarted,
    UnownedListUpdated,
    parse_event,
)
from nuzlol.engine.rng import new_seed, seed_commitment
from nuzlol.engine.state import RunStatus

CORRECTABLE_EVENTS = frozenset({"game_detected", "game_finished", "game_cancelled"})


class NotFound(LookupError):
    pass


@dataclass(frozen=True)
class Applied:
    seq: int
    state: RunState
    effects: tuple[EffectBase, ...]


@dataclass(frozen=True)
class SkippedEvent:
    """Événement du journal refusé lors d'un rejeu (conséquence d'une correction)."""

    seq: int
    type: str
    code: str
    message: str


@dataclass(frozen=True)
class MemberDiff:
    member_id: str
    alive_before: list[int]
    alive_after: list[int]
    dead_before: list[int]
    dead_after: list[int]
    eliminated_before: bool
    eliminated_after: bool


@dataclass(frozen=True)
class CorrectionPreview:
    target_seq: int
    status_before: RunStatus
    status_after: RunStatus
    members: list[MemberDiff] = field(default_factory=list[MemberDiff])
    skipped: list[SkippedEvent] = field(default_factory=list[SkippedEvent])

    @property
    def has_changes(self) -> bool:
        return bool(self.members) or self.status_before != self.status_after


@dataclass(frozen=True)
class _LogEntry:
    seq: int
    type: str
    payload: dict[str, Any] | None
    occurred_at: datetime


@dataclass
class _Replayed:
    state: RunState
    steps: list[tuple[int, tuple[EffectBase, ...], datetime]]
    skipped: list[SkippedEvent]


def _event_type(event: EventBase) -> str:
    return str(event.model_dump(mode="json")["type"])


class RunService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        publisher: EffectPublisher | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._sessions = sessions
        self._publisher: EffectPublisher = publisher or NullPublisher()
        self._clock = clock

    # --- Création et membres --------------------------------------------------------------

    async def create_run(
        self,
        *,
        owner_id: uuid.UUID,
        name: str,
        kind: RunKind,
        ruleset: Ruleset,
        ruleset_source_id: uuid.UUID | None = None,
        previous_run_id: uuid.UUID | None = None,
    ) -> uuid.UUID:
        """Crée la run (lobby) avec une copie figée du ruleset ; l'owner en est membre."""
        async with self._sessions.begin() as session:
            owner = await self._user(session, owner_id)
            run_id = uuid.uuid4()
            seed = new_seed()
            run = Run(
                id=run_id,
                name=name,
                kind=kind,
                status=RunStatus.LOBBY,
                created_by=owner_id,
                ruleset_source_id=ruleset_source_id,
                ruleset_snapshot=ruleset.to_dict(),
                previous_run_id=previous_run_id,
                seed=seed,
                seed_commitment=seed_commitment(seed),
                state=RunState.new(str(run_id), kind).model_dump(mode="json"),
                last_seq=0,
            )
            session.add(run)
            session.add(RunMember(run_id=run_id, user_id=owner_id, role=MemberRole.OWNER))
            await session.flush()
            applied = await self._apply(session, run, self._joined(owner), actor_id=owner_id)
        await self._publisher.published(run_id, applied.seq, applied.effects)
        return run_id

    async def restart(self, run_id: uuid.UUID) -> uuid.UUID:
        """Relance une run terminée : nouvelle run (lobby) avec les mêmes membres et le même
        ruleset figé, chaînée à l'ancienne. Tout repart du choix du starter, compteur à zéro."""
        async with self._sessions() as session:
            old = await session.get(Run, run_id)
            if old is None:
                raise NotFound(f"Run inconnue : {run_id}")
            if old.status is not RunStatus.FINISHED:
                raise RuleViolation("run_not_finished", "Seule une run terminée peut être relancée")
            if await session.scalar(select(Run.id).where(Run.previous_run_id == run_id)):
                raise RuleViolation("already_restarted", "Cette run a déjà été relancée")
            members = (
                await session.scalars(
                    select(RunMember)
                    .where(RunMember.run_id == run_id)
                    .order_by(RunMember.joined_at)
                )
            ).all()
            name, kind, snapshot = old.name, old.kind, old.ruleset_snapshot
            source = old.ruleset_source_id
        owner = next(m for m in members if m.role is MemberRole.OWNER)
        try:
            new_id = await self.create_run(
                owner_id=owner.user_id,
                name=name,
                kind=kind,
                ruleset=Ruleset.from_dict(snapshot),
                ruleset_source_id=source,
                previous_run_id=run_id,
            )
        except IntegrityError as exc:  # relance simultanée
            raise RuleViolation("already_restarted", "Cette run a déjà été relancée") from exc
        for member in members:
            if member.role is not MemberRole.OWNER:
                await self.add_member(new_id, member.user_id)
        async with self._sessions.begin() as session:
            await session.execute(
                update(User)
                .where(
                    User.id.in_([m.user_id for m in members]),
                    (User.active_run_id == run_id) | User.active_run_id.is_(None),
                )
                .values(active_run_id=new_id)
            )
        return new_id

    async def add_member(
        self, run_id: uuid.UUID, user_id: uuid.UUID, role: MemberRole = MemberRole.MEMBER
    ) -> Applied:
        async with self._sessions.begin() as session:
            run = await self._lock(session, run_id)
            user = await self._user(session, user_id)
            applied = await self._apply(session, run, self._joined(user), actor_id=user_id)
            session.add(RunMember(run_id=run_id, user_id=user_id, role=role))
        await self._publisher.published(run_id, applied.seq, applied.effects)
        return applied

    async def start_run(
        self,
        run_id: uuid.UUID,
        *,
        actor_id: uuid.UUID | None,
        champion_pool: Sequence[int] | None = None,
    ) -> Applied:
        """Lance la run : le pool de champions (Data Dragon par défaut) est figé."""
        async with self._sessions.begin() as session:
            run = await self._lock(session, run_id)
            if champion_pool is None:
                keys = await session.scalars(select(Champion.key).order_by(Champion.key))
                champion_pool = list(keys)
            applied = await self._apply(
                session, run, RunStarted(champion_pool=list(champion_pool)), actor_id=actor_id
            )
        await self._publisher.published(run_id, applied.seq, applied.effects)
        return applied

    # --- Soumission générique (API, worker, saisie manuelle) ------------------------------

    async def submit(
        self,
        run_id: uuid.UUID,
        event: EventBase,
        *,
        actor_id: uuid.UUID | None = None,
        occurred_at: datetime | None = None,
        reason: str | None = None,
    ) -> Applied:
        """Applique un événement. `RuleViolation` / `AlreadyProcessed` : rien n'est écrit."""
        async with self._sessions.begin() as session:
            run = await self._lock(session, run_id)
            applied = await self._apply(
                session, run, event, actor_id=actor_id, occurred_at=occurred_at, reason=reason
            )
        await self._publisher.published(run_id, applied.seq, applied.effects)
        return applied

    async def set_unowned_champions(self, user_id: uuid.UUID, champions: Sequence[int]) -> None:
        """Met à jour la liste du profil et la propage aux runs non terminées du joueur."""
        champions = sorted(set(champions))
        published: list[tuple[uuid.UUID, Applied]] = []
        async with self._sessions.begin() as session:
            user = await self._user(session, user_id)
            user.unowned_champions = list(champions)
            runs = await session.scalars(
                select(Run)
                .join(RunMember, RunMember.run_id == Run.id)
                .where(RunMember.user_id == user_id, Run.status != RunStatus.FINISHED)
                .order_by(Run.id)
                .with_for_update(of=Run)
            )
            for run in runs.all():
                event = UnownedListUpdated(member_id=str(user_id), champions=champions)
                published.append((run.id, await self._apply(session, run, event, actor_id=user_id)))
        for run_id, applied in published:
            await self._publisher.published(run_id, applied.seq, applied.effects)

    # --- Lecture --------------------------------------------------------------------------

    async def load(self, run_id: uuid.UUID) -> tuple[RunState, Ruleset]:
        async with self._sessions() as session:
            run = await session.get(Run, run_id)
            if run is None:
                raise NotFound(f"Run inconnue : {run_id}")
            return RunState.model_validate(run.state), Ruleset.from_dict(run.ruleset_snapshot)

    # --- Corrections et reconstruction ----------------------------------------------------

    async def preview_correction(
        self, run_id: uuid.UUID, target_seq: int, payload: dict[str, Any] | None
    ) -> CorrectionPreview:
        """Conséquences d'une correction, sans rien écrire."""
        async with self._sessions() as session:
            run = await session.get(Run, run_id)
            if run is None:
                raise NotFound(f"Run inconnue : {run_id}")
            log = await self._effective_log(session, run)
            self._check_correction(log, target_seq, payload)
            replayed = self._replay(run, log, {target_seq: payload})
            return self._preview(run, target_seq, replayed)

    async def correct(
        self,
        run_id: uuid.UUID,
        target_seq: int,
        payload: dict[str, Any] | None,
        *,
        actor_id: uuid.UUID,
        reason: str,
    ) -> CorrectionPreview:
        """Corrige (ou annule si `payload` est None) un événement de partie, puis rejoue."""
        if not reason.strip():
            raise RuleViolation("reason_required", "Une correction doit être justifiée")
        async with self._sessions.begin() as session:
            run = await self._lock(session, run_id)
            log = await self._effective_log(session, run)
            self._check_correction(log, target_seq, payload)
            replayed = self._replay(run, log, {target_seq: payload})
            preview = self._preview(run, target_seq, replayed)
            session.add(
                RunEventCorrection(
                    run_id=run_id,
                    target_seq=target_seq,
                    payload=payload,
                    actor_user_id=actor_id,
                    reason=reason,
                )
            )
            await self._write_replay(session, run, replayed)
        await self._publisher.rebuilt(run_id)
        return preview

    async def rebuild(self, run_id: uuid.UUID) -> list[SkippedEvent]:
        """Reconstruit état et projections à partir du journal (maintenance)."""
        async with self._sessions.begin() as session:
            run = await self._lock(session, run_id)
            replayed = self._replay(run, await self._effective_log(session, run), {})
            await self._write_replay(session, run, replayed)
        await self._publisher.rebuilt(run_id)
        return replayed.skipped

    # --- Interne --------------------------------------------------------------------------

    @staticmethod
    def _joined(user: User) -> MemberJoined:
        unowned = [int(c) for c in user.unowned_champions]
        return MemberJoined(member_id=str(user.id), unowned=unowned)

    @staticmethod
    async def _user(session: AsyncSession, user_id: uuid.UUID) -> User:
        user = await session.get(User, user_id)
        if user is None:
            raise NotFound(f"Utilisateur inconnu : {user_id}")
        return user

    @staticmethod
    async def _lock(session: AsyncSession, run_id: uuid.UUID) -> Run:
        run = await session.scalar(select(Run).where(Run.id == run_id).with_for_update())
        if run is None:
            raise NotFound(f"Run inconnue : {run_id}")
        return run

    async def _apply(
        self,
        session: AsyncSession,
        run: Run,
        event: EventBase,
        *,
        actor_id: uuid.UUID | None,
        occurred_at: datetime | None = None,
        reason: str | None = None,
    ) -> Applied:
        state = RunState.model_validate(run.state)
        ruleset = Ruleset.from_dict(run.ruleset_snapshot)
        outcome = process(state, event, ruleset, Rng(run.seed))
        seq = run.last_seq + 1
        at = occurred_at or self._clock()
        session.add(
            RunEvent(
                run_id=run.id,
                seq=seq,
                type=_event_type(event),
                payload=event.model_dump(mode="json"),
                actor_user_id=actor_id,
                reason=reason,
                occurred_at=at,
            )
        )
        await projections.apply(session, run, seq, outcome.effects, at)
        run.state = outcome.state.model_dump(mode="json")
        run.last_seq = seq
        return Applied(seq=seq, state=outcome.state, effects=outcome.effects)

    @staticmethod
    async def _effective_log(session: AsyncSession, run: Run) -> list[_LogEntry]:
        """Journal en tenant compte des corrections (la plus récente l'emporte)."""
        corrections: dict[int, dict[str, Any] | None] = {}
        rows = await session.scalars(
            select(RunEventCorrection)
            .where(RunEventCorrection.run_id == run.id)
            .order_by(RunEventCorrection.id)
        )
        for correction in rows:
            corrections[correction.target_seq] = correction.payload
        events = await session.scalars(
            select(RunEvent).where(RunEvent.run_id == run.id).order_by(RunEvent.seq)
        )
        return [
            _LogEntry(
                seq=e.seq,
                type=e.type,
                payload=corrections.get(e.seq, e.payload),
                occurred_at=e.occurred_at,
            )
            for e in events
        ]

    @staticmethod
    def _check_correction(
        log: list[_LogEntry], target_seq: int, payload: dict[str, Any] | None
    ) -> None:
        target = next((e for e in log if e.seq == target_seq), None)
        if target is None:
            raise NotFound(f"Événement {target_seq} introuvable")
        if target.type not in CORRECTABLE_EVENTS:
            raise RuleViolation(
                "not_correctable", "Seuls les événements de partie peuvent être corrigés"
            )
        if payload is None:
            return
        corrected: Event = parse_event(payload)
        original = parse_event(target.payload) if target.payload is not None else None
        if _event_type(corrected) != target.type:
            raise RuleViolation("type_mismatch", "La correction doit garder le type d'événement")
        if (
            original is not None
            and isinstance(corrected, GameEventBase)
            and isinstance(original, GameEventBase)
            and (corrected.member_id, corrected.match_id) != (original.member_id, original.match_id)
        ):
            raise RuleViolation("identity_mismatch", "La correction doit viser le même match")

    @staticmethod
    def _replay(
        run: Run, log: list[_LogEntry], overrides: dict[int, dict[str, Any] | None]
    ) -> _Replayed:
        state = RunState.new(str(run.id), run.kind)
        ruleset = Ruleset.from_dict(run.ruleset_snapshot)
        rng = Rng(run.seed)
        steps: list[tuple[int, tuple[EffectBase, ...], datetime]] = []
        skipped: list[SkippedEvent] = []
        for entry in log:
            payload = overrides.get(entry.seq, entry.payload)
            if payload is None:
                continue  # événement annulé
            try:
                outcome = process(state, parse_event(payload), ruleset, rng)
            except RuleViolation as exc:
                skipped.append(SkippedEvent(entry.seq, entry.type, exc.code, exc.message))
                continue
            steps.append((entry.seq, outcome.effects, entry.occurred_at))
            state = outcome.state
        return _Replayed(state=state, steps=steps, skipped=skipped)

    @staticmethod
    async def _write_replay(session: AsyncSession, run: Run, replayed: _Replayed) -> None:
        await projections.clear(session, run)
        await session.flush()
        for seq, effects, at in replayed.steps:
            await projections.apply(session, run, seq, effects, at)
        run.state = replayed.state.model_dump(mode="json")

    @staticmethod
    def _preview(run: Run, target_seq: int, replayed: _Replayed) -> CorrectionPreview:
        before = RunState.model_validate(run.state)
        after = replayed.state
        diffs: list[MemberDiff] = []
        for member_id in sorted(set(before.members) | set(after.members)):
            b = before.members.get(member_id)
            a = after.members.get(member_id)
            diff = MemberDiff(
                member_id=member_id,
                alive_before=b.alive if b else [],
                alive_after=a.alive if a else [],
                dead_before=b.dead if b else [],
                dead_after=a.dead if a else [],
                eliminated_before=b.eliminated if b else False,
                eliminated_after=a.eliminated if a else False,
            )
            if (diff.alive_before, diff.dead_before, diff.eliminated_before) != (
                diff.alive_after,
                diff.dead_after,
                diff.eliminated_after,
            ):
                diffs.append(diff)
        return CorrectionPreview(
            target_seq=target_seq,
            status_before=before.status,
            status_after=after.status,
            members=diffs,
            skipped=replayed.skipped,
        )
