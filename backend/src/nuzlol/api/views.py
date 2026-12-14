"""Construction des vues renvoyées par l'API à partir de la base."""

from __future__ import annotations

import uuid
from dataclasses import asdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from nuzlol.api.schemas import (
    CorrectionPreviewView,
    MemberDiffView,
    MemberView,
    RunSummary,
    RunView,
    SkippedEventView,
)
from nuzlol.db.models import LiveGame, RiotAccount, Run, RunMember, User
from nuzlol.domain.pauses import open_pauses
from nuzlol.domain.runs import CorrectionPreview
from nuzlol.engine import Ruleset, RunState, next_game
from nuzlol.engine.state import RunStatus


async def run_summaries(session: AsyncSession, user: User) -> list[RunSummary]:
    counts = select(RunMember.run_id, func.count().label("n")).group_by(RunMember.run_id).subquery()
    rows = await session.execute(
        select(Run, RunMember.role, counts.c.n)
        .join(RunMember, RunMember.run_id == Run.id)
        .join(counts, counts.c.run_id == Run.id)
        .where(RunMember.user_id == user.id)
        .order_by(Run.created_at.desc())
    )
    return [
        RunSummary(
            id=run.id,
            name=run.name,
            kind=run.kind,
            status=run.status,
            role=role,
            member_count=n,
            created_at=run.created_at,
            ended_at=run.ended_at,
            is_active=run.id == user.active_run_id,
        )
        for run, role, n in rows
    ]


async def run_view(session: AsyncSession, run: Run, viewer: uuid.UUID) -> RunView:
    state = RunState.model_validate(run.state)
    ruleset = Ruleset.from_dict(run.ruleset_snapshot)
    rows = await session.execute(
        select(RunMember, User)
        .join(User, User.id == RunMember.user_id)
        .where(RunMember.run_id == run.id)
        .order_by(RunMember.joined_at)
    )
    playing = set(
        await session.scalars(
            select(RiotAccount.user_id)
            .join(LiveGame, LiveGame.riot_account_id == RiotAccount.id)
            .where(LiveGame.run_id == run.id, LiveGame.ended_at.is_(None))
        )
    )
    pauses = await open_pauses(session, run.id)
    members: list[MemberView] = []
    my_role = None
    for member, user in rows:
        if user.id == viewer:
            my_role = member.role
        engine_member = state.members.get(str(user.id))
        started = engine_member is not None and engine_member.has_started
        show_next = started and state.status is RunStatus.ACTIVE and not member.eliminated
        current = (
            max(engine_member.pending.values(), key=lambda p: p.ordinal, default=None)
            if engine_member
            else None
        )
        members.append(
            MemberView(
                user_id=user.id,
                display_name=user.display_name,
                avatar_url=user.avatar_url,
                role=member.role,
                eliminated=member.eliminated,
                in_game=user.id in playing,
                alive=engine_member.alive if engine_member else [],
                dead=engine_member.dead if engine_member else [],
                starter_offer=engine_member.starter_offer if engine_member else None,
                current_game=current,
                next_game=next_game(state, ruleset, str(user.id)) if show_next else None,
                paused_since=pauses.get(user.id),
            )
        )
    assert my_role is not None, "la vue d'une run est réservée à ses membres"
    return RunView(
        id=run.id,
        name=run.name,
        kind=run.kind,
        status=run.status,
        my_role=my_role,
        created_at=run.created_at,
        started_at=run.started_at,
        ended_at=run.ended_at,
        end_reason=run.end_reason,
        seed_commitment=run.seed_commitment,
        seed=run.seed.hex() if run.status is RunStatus.FINISHED else None,
        previous_run_id=run.previous_run_id,
        ruleset=run.ruleset_snapshot,
        members=members,
    )


def correction_view(preview: CorrectionPreview) -> CorrectionPreviewView:
    return CorrectionPreviewView(
        target_seq=preview.target_seq,
        status_before=preview.status_before,
        status_after=preview.status_after,
        has_changes=preview.has_changes,
        members=[MemberDiffView(**asdict(m)) for m in preview.members],
        skipped=[SkippedEventView(**asdict(s)) for s in preview.skipped],
    )
