"""Pause d'un joueur dans une run : les parties qu'il commence pendant une pause ne comptent
pas. Les périodes de pause sont gardées (début, fin) car les résultats des parties arrivent
souvent après coup : c'est l'heure de début d'une partie qui décide si elle compte.

Le tracker (worker) applique le filtre ; ce module ne fait que tenir les périodes à jour.
Les fonctions ne commitent pas : c'est à l'appelant de le faire.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from nuzlol.db.models import MemberPause, Run, RunMember
from nuzlol.engine.state import RunStatus


class PauseError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


async def _open_pause(
    session: AsyncSession, run_id: uuid.UUID, user_id: uuid.UUID
) -> MemberPause | None:
    return await session.scalar(
        select(MemberPause)
        .where(
            MemberPause.run_id == run_id,
            MemberPause.user_id == user_id,
            MemberPause.ended_at.is_(None),
        )
        .with_for_update()
    )


async def pause(session: AsyncSession, run: Run, user_id: uuid.UUID, now: datetime) -> None:
    """Met en pause la participation du joueur à la run."""
    if run.status is not RunStatus.ACTIVE:
        raise PauseError("run_inactive", "La pause n'est possible que pendant une run en cours")
    member = await session.get(RunMember, (run.id, user_id))
    if member is not None and member.eliminated:
        raise PauseError("member_eliminated", "Un joueur éliminé ne peut pas se mettre en pause")
    if await _open_pause(session, run.id, user_id) is not None:
        raise PauseError("already_paused", "Tu es déjà en pause")
    session.add(MemberPause(run_id=run.id, user_id=user_id, started_at=now))
    await session.flush()


async def resume(session: AsyncSession, run: Run, user_id: uuid.UUID, now: datetime) -> None:
    """Termine la pause en cours du joueur."""
    current = await _open_pause(session, run.id, user_id)
    if current is None:
        raise PauseError("not_paused", "Tu n'es pas en pause")
    current.ended_at = now
    await session.flush()


async def paused_at(
    session: AsyncSession, run_id: uuid.UUID, user_id: uuid.UUID, at: datetime
) -> bool:
    """Le joueur était-il en pause à l'instant `at` (début inclus, fin exclue) ?"""
    return bool(
        await session.scalar(
            select(
                exists().where(
                    MemberPause.run_id == run_id,
                    MemberPause.user_id == user_id,
                    MemberPause.started_at <= at,
                    or_(MemberPause.ended_at.is_(None), MemberPause.ended_at > at),
                )
            )
        )
    )


async def open_pauses(session: AsyncSession, run_id: uuid.UUID) -> dict[uuid.UUID, datetime]:
    """Pauses en cours de la run : joueur → début de la pause."""
    rows = await session.execute(
        select(MemberPause.user_id, MemberPause.started_at).where(
            MemberPause.run_id == run_id, MemberPause.ended_at.is_(None)
        )
    )
    return {user_id: started_at for user_id, started_at in rows}
