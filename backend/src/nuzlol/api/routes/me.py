from __future__ import annotations

import uuid
from typing import Any, cast

from fastapi import APIRouter
from sqlalchemy import CursorResult, delete, select

from nuzlol.api.deps import ContainerDep, CurrentUser, DbSession
from nuzlol.api.errors import ApiError
from nuzlol.api.schemas import (
    ActiveRunIn,
    MeView,
    RiotAccountView,
    UnownedIn,
    UserView,
    VerificationIn,
    VerificationView,
)
from nuzlol.api.views import run_summaries
from nuzlol.db.models import RiotAccount, Run, RunMember, User
from nuzlol.domain.accounts import check_verification, start_verification
from nuzlol.domain.stats import Records, user_records
from nuzlol.engine.state import RunStatus

router = APIRouter(prefix="/api", tags=["profil"])


async def _me(session: DbSession, user: User) -> MeView:
    accounts = await session.scalars(
        select(RiotAccount).where(RiotAccount.user_id == user.id).order_by(RiotAccount.created_at)
    )
    return MeView(
        user=UserView.model_validate(user),
        riot_accounts=[RiotAccountView.model_validate(a) for a in accounts],
        runs=await run_summaries(session, user),
    )


@router.get("/me")
async def get_me(user: CurrentUser, session: DbSession) -> MeView:
    return await _me(session, user)


@router.get("/me/records")
async def records(user: CurrentUser, session: DbSession) -> Records:
    """Historique de mes runs, records et totaux par champion."""
    return await user_records(session, user.id)


@router.put("/me/unowned")
async def set_unowned(body: UnownedIn, user: CurrentUser, container: ContainerDep) -> list[int]:
    """Champions non possédés en jeu : exclus des tirages (propagé aux runs en cours)."""
    await container.runs.set_unowned_champions(user.id, body.champions)
    return sorted(set(body.champions))


@router.put("/me/active-run")
async def set_active_run(body: ActiveRunIn, user: CurrentUser, session: DbSession) -> UserView:
    """Run à laquelle les prochaines parties du joueur sont rattachées."""
    if body.run_id is not None:
        member = await session.get(RunMember, (body.run_id, user.id))
        run = await session.get(Run, body.run_id) if member else None
        if run is None:
            raise ApiError(404, "run_not_found", "Run introuvable")
        if run.status is RunStatus.FINISHED:
            raise ApiError(409, "run_finished", "Cette run est terminée")
    db_user = await session.get(User, user.id)
    assert db_user is not None
    db_user.active_run_id = body.run_id
    await session.commit()
    return UserView.model_validate(db_user)


# --- Comptes Riot -----------------------------------------------------------------------------


@router.post("/riot-accounts/verifications", status_code=201)
async def begin_link(
    body: VerificationIn, user: CurrentUser, session: DbSession, container: ContainerDep
) -> VerificationView:
    verification = await start_verification(session, container.riot, user.id, body.riot_id)
    await session.commit()
    return VerificationView.model_validate(verification)


@router.post("/riot-accounts/verifications/{verification_id}/check")
async def finish_link(
    verification_id: uuid.UUID, user: CurrentUser, session: DbSession, container: ContainerDep
) -> RiotAccountView:
    try:
        account = await check_verification(session, container.riot, user.id, verification_id)
    finally:
        await session.commit()  # garde aussi le passage à « expirée »
    return RiotAccountView.model_validate(account)


@router.delete("/riot-accounts/{account_id}", status_code=204)
async def unlink(account_id: uuid.UUID, user: CurrentUser, session: DbSession) -> None:
    result = cast(
        CursorResult[Any],
        await session.execute(
            delete(RiotAccount).where(RiotAccount.id == account_id, RiotAccount.user_id == user.id)
        ),
    )
    if result.rowcount == 0:
        raise ApiError(404, "account_not_found", "Compte introuvable")
    await session.commit()
