"""Projections : traduisent les effets du moteur en lignes interrogeables.

Toutes ces tables se reconstruisent à partir du journal (`clear` puis rejeu).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from nuzlol.db.models import RosterEntry, Run, RunEffect, RunGame, RunMember
from nuzlol.engine.effects import (
    ChampionAcquired,
    ChampionDied,
    EffectBase,
    GameRecorded,
    MemberEliminated,
    RunActivated,
    RunEnded,
)
from nuzlol.engine.state import ChampionStatus, RunStatus


async def clear(session: AsyncSession, run: Run) -> None:
    for model in (RunEffect, RosterEntry, RunGame):
        await session.execute(delete(model).where(model.run_id == run.id))
    await session.execute(
        update(RunMember).where(RunMember.run_id == run.id).values(eliminated=False)
    )
    run.status = RunStatus.LOBBY
    run.started_at = None
    run.ended_at = None
    run.end_reason = None


async def apply(
    session: AsyncSession,
    run: Run,
    seq: int,
    effects: Sequence[EffectBase],
    occurred_at: datetime,
) -> None:
    for idx, effect in enumerate(effects):
        payload = effect.model_dump(mode="json")
        session.add(
            RunEffect(
                run_id=run.id,
                event_seq=seq,
                idx=idx,
                type=payload["type"],
                payload=payload,
                occurred_at=occurred_at,
            )
        )
        await _project(session, run, seq, effect, occurred_at)
    await session.flush()


async def _project(
    session: AsyncSession, run: Run, seq: int, effect: EffectBase, at: datetime
) -> None:
    match effect:
        case RunActivated():
            run.status = RunStatus.ACTIVE
            run.started_at = at
        case RunEnded(reason=reason):
            run.status = RunStatus.FINISHED
            run.ended_at = at
            run.end_reason = reason
        case ChampionAcquired():
            session.add(
                RosterEntry(
                    run_id=run.id,
                    member_user_id=uuid.UUID(effect.member_id),
                    champion_key=effect.champion,
                    status=ChampionStatus.ALIVE.value,
                    source=effect.source.value,
                    acquired_match_id=effect.match_id,
                    acquired_at=at,
                )
            )
            # La mort éventuelle dans le même événement doit voir cette ligne.
            await session.flush()
        case ChampionDied():
            await session.execute(
                update(RosterEntry)
                .where(
                    RosterEntry.run_id == run.id,
                    RosterEntry.member_user_id == uuid.UUID(effect.member_id),
                    RosterEntry.champion_key == effect.champion,
                )
                .values(
                    status=ChampionStatus.DEAD.value,
                    died_match_id=effect.match_id,
                    died_at=at,
                    death_reason=effect.reason.value,
                )
            )
        case MemberEliminated():
            await session.execute(
                update(RunMember)
                .where(
                    RunMember.run_id == run.id,
                    RunMember.user_id == uuid.UUID(effect.member_id),
                )
                .values(eliminated=True)
            )
        case GameRecorded():
            session.add(
                RunGame(
                    run_id=run.id,
                    member_user_id=uuid.UUID(effect.member_id),
                    match_id=effect.match_id,
                    event_seq=seq,
                    status=effect.status,
                    reason=effect.reason,
                    champion_key=effect.champion,
                    queue_id=effect.queue_id,
                    win=effect.win,
                    game_type=effect.game_type.value if effect.game_type else None,
                    ordinal=effect.ordinal,
                    live=effect.live,
                    kills={str(c): n for c, n in effect.kills.items()},
                    captured=list(effect.captured),
                    manual=effect.manual,
                    occurred_at=at,
                )
            )
        case _:
            pass  # Effet purement informatif : conservé dans run_effects uniquement.
