"""Invitations à une run : un code aléatoire (montré une seule fois), stocké haché."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from nuzlol.db.base import utcnow
from nuzlol.db.models import Run, RunInvite, RunMember
from nuzlol.domain.runs import Applied, RunService
from nuzlol.engine import RuleViolation
from nuzlol.engine.state import RunStatus


class InviteError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def hash_code(code: str) -> str:
    return hashlib.sha256(code.strip().encode()).hexdigest()


async def create_invite(
    session: AsyncSession,
    run_id: uuid.UUID,
    created_by: uuid.UUID,
    *,
    max_uses: int | None = None,
    expires_in: timedelta | None = timedelta(days=7),
) -> tuple[RunInvite, str]:
    code = secrets.token_urlsafe(9)
    invite = RunInvite(
        run_id=run_id,
        code_hash=hash_code(code),
        created_by=created_by,
        max_uses=max_uses,
        expires_at=utcnow() + expires_in if expires_in else None,
    )
    session.add(invite)
    await session.flush()
    return invite, code


async def find_invite(session: AsyncSession, code: str) -> tuple[RunInvite, Run]:
    invite = await session.scalar(select(RunInvite).where(RunInvite.code_hash == hash_code(code)))
    if invite is None or invite.revoked_at is not None:
        raise InviteError("invite_not_found", "Invitation invalide")
    if invite.expires_at is not None and invite.expires_at <= utcnow():
        raise InviteError("invite_expired", "Invitation expirée")
    if invite.max_uses is not None and invite.uses >= invite.max_uses:
        raise InviteError("invite_used_up", "Invitation déjà utilisée")
    run = await session.get(Run, invite.run_id)
    if run is None or run.status is RunStatus.FINISHED:
        raise InviteError("run_finished", "Cette run est terminée")
    return invite, run


async def join_with_code(
    session: AsyncSession, service: RunService, code: str, user_id: uuid.UUID
) -> tuple[Run, Applied]:
    """Rejoint la run. La place est réservée d'abord (UPDATE conditionnel) : deux arrivées
    simultanées ne peuvent pas dépasser `max_uses`. En cas d'échec, l'appelant annule la
    transaction et la place est rendue."""
    invite, run = await find_invite(session, code)
    if await session.get(RunMember, (run.id, user_id)) is not None:
        raise InviteError("already_member", "Tu es déjà membre de cette run")
    reserved: CursorResult[Any] = cast(
        Any,
        await session.execute(
            update(RunInvite)
            .where(
                RunInvite.id == invite.id,
                (RunInvite.max_uses.is_(None)) | (RunInvite.uses < RunInvite.max_uses),
            )
            .values(uses=RunInvite.uses + 1)
        ),
    )
    if reserved.rowcount == 0:
        raise InviteError("invite_used_up", "Invitation déjà utilisée")
    try:
        applied = await service.add_member(run.id, user_id)
    except RuleViolation as exc:
        raise InviteError(exc.code, exc.message) from exc
    return run, applied
