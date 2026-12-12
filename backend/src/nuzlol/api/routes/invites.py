from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import func, select

from nuzlol.api.deps import ContainerDep, CurrentUser, DbSession
from nuzlol.api.schemas import InvitePreview, RunSummary
from nuzlol.api.views import run_summaries
from nuzlol.db.models import RunMember, User
from nuzlol.domain.invites import find_invite, join_with_code

router = APIRouter(prefix="/api/invites", tags=["invitations"])


@router.get("/{code}")
async def preview_invite(code: str, user: CurrentUser, session: DbSession) -> InvitePreview:
    _, run = await find_invite(session, code)
    count = await session.scalar(select(func.count()).where(RunMember.run_id == run.id))
    return InvitePreview(
        run_id=run.id,
        run_name=run.name,
        kind=run.kind,
        status=run.status,
        member_count=int(count or 0),
    )


@router.post("/{code}/join")
async def join(
    code: str, user: CurrentUser, session: DbSession, container: ContainerDep
) -> RunSummary:
    run, _ = await join_with_code(session, container.runs, code, user.id)
    db_user = await session.get(User, user.id)
    assert db_user is not None
    if db_user.active_run_id is None:
        db_user.active_run_id = run.id
    await session.commit()
    return next(s for s in await run_summaries(session, db_user) if s.id == run.id)
