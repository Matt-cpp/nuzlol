"""Routes d'une run. Toutes celles qui portent `{run_id}` exigent d'en être membre."""

from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from nuzlol.api.deps import (
    ContainerDep,
    CurrentUser,
    DbSession,
    MemberDep,
    Membership,
    OwnerDep,
)
from nuzlol.api.errors import ApiError
from nuzlol.api.schemas import (
    CorrectionApplyIn,
    CorrectionIn,
    CorrectionPreviewView,
    EffectView,
    EventView,
    GameView,
    InviteCreated,
    InviteIn,
    InviteView,
    ManualGameIn,
    RunCreate,
    RunSummary,
    RunView,
    StarterIn,
    SyncView,
)
from nuzlol.api.views import correction_view, run_summaries, run_view
from nuzlol.db.base import utcnow
from nuzlol.db.models import (
    RulesetRecord,
    Run,
    RunEffect,
    RunEvent,
    RunEventCorrection,
    RunGame,
    RunInvite,
    RunMember,
    User,
)
from nuzlol.domain.invites import create_invite
from nuzlol.domain.pauses import PauseError, pause, resume
from nuzlol.domain.stats import MemberStats, run_stats
from nuzlol.engine import Ruleset
from nuzlol.engine.events import GameFinished, StarterChosen
from nuzlol.realtime import RedisPublisher, run_event_stream
from nuzlol.worker.tracker import Tracker

router = APIRouter(prefix="/api/runs", tags=["runs"])


async def _set_active_if_none(session: DbSession, user_id: uuid.UUID, run_id: uuid.UUID) -> None:
    user = await session.get(User, user_id)
    if user is not None and user.active_run_id is None:
        user.active_run_id = run_id
        await session.commit()


@router.get("")
async def list_runs(user: CurrentUser, session: DbSession) -> list[RunSummary]:
    return await run_summaries(session, user)


@router.post("", status_code=201)
async def create_run(
    body: RunCreate, user: CurrentUser, session: DbSession, container: ContainerDep
) -> RunSummary:
    source_id = None
    if body.ruleset is not None and body.ruleset_id is not None:
        raise ApiError(422, "ambiguous_ruleset", "Donner `ruleset` ou `ruleset_id`, pas les deux")
    if body.ruleset_id is not None:
        record = await session.get(RulesetRecord, body.ruleset_id)
        if record is None or record.owner_id != user.id:
            raise ApiError(404, "ruleset_not_found", "Ruleset introuvable")
        ruleset, source_id = Ruleset.from_dict(record.config), record.id
    elif body.ruleset is not None:
        try:
            ruleset = Ruleset.from_dict(body.ruleset)
        except ValidationError as exc:
            raise ApiError(422, "invalid_ruleset", f"Ruleset invalide : {exc.errors()}") from exc
    else:
        ruleset = container.default_ruleset
    run_id = await container.runs.create_run(
        owner_id=user.id,
        name=body.name,
        kind=body.kind,
        ruleset=ruleset,
        ruleset_source_id=source_id,
    )
    await _set_active_if_none(session, user.id, run_id)
    refreshed = await session.get(User, user.id)
    assert refreshed is not None
    return next(s for s in await run_summaries(session, refreshed) if s.id == run_id)


@router.get("/{run_id}")
async def get_run(membership: MemberDep, session: DbSession) -> RunView:
    return await run_view(session, membership.run, membership.user.id)


@router.post("/{run_id}/start")
async def start_run(membership: OwnerDep, session: DbSession, container: ContainerDep) -> RunView:
    await container.runs.start_run(membership.run.id, actor_id=membership.user.id)
    await session.refresh(membership.run)
    return await run_view(session, membership.run, membership.user.id)


@router.post("/{run_id}/starter")
async def choose_starter(
    body: StarterIn, membership: MemberDep, session: DbSession, container: ContainerDep
) -> RunView:
    user_id = membership.user.id
    event = StarterChosen(member_id=str(user_id), champion=body.champion)
    await container.runs.submit(membership.run.id, event, actor_id=user_id)
    await session.refresh(membership.run)
    return await run_view(session, membership.run, user_id)


@router.post("/{run_id}/pause")
async def pause_me(membership: MemberDep, session: DbSession, container: ContainerDep) -> RunView:
    """Le joueur met sa participation en pause : les parties qu'il commence ne comptent plus."""
    return await _set_paused(membership, session, container, paused=True)


@router.post("/{run_id}/resume")
async def resume_me(membership: MemberDep, session: DbSession, container: ContainerDep) -> RunView:
    """Fin de la pause du joueur : ses parties comptent à nouveau."""
    return await _set_paused(membership, session, container, paused=False)


async def _set_paused(
    membership: Membership, session: DbSession, container: ContainerDep, *, paused: bool
) -> RunView:
    run, user_id = membership.run, membership.user.id
    try:
        await (pause if paused else resume)(session, run, user_id, utcnow())
        await session.commit()
    except PauseError as exc:
        await session.rollback()
        raise ApiError(409, exc.code, exc.message) from exc
    except IntegrityError as exc:  # deux demandes simultanées : une seule pause ouverte
        await session.rollback()
        raise ApiError(409, "already_paused", "Tu es déjà en pause") from exc
    if container.redis is not None:
        await RedisPublisher(container.redis).presence(run.id)
    await session.refresh(run)
    return await run_view(session, run, user_id)


@router.get("/{run_id}/live", response_class=StreamingResponse)
async def live(membership: MemberDep, container: ContainerDep) -> StreamingResponse:
    """Flux temps réel (SSE) de la run, réservé à ses membres."""
    if container.redis is None:
        raise ApiError(503, "realtime_unavailable", "Temps réel indisponible")
    run_id, user_id = membership.run.id, membership.user.id

    async def still_allowed() -> bool:
        async with container.sessions() as session:
            return await session.get(RunMember, (run_id, user_id)) is not None

    return StreamingResponse(
        run_event_stream(container.redis, run_id, still_allowed),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


SYNC_COOLDOWN_SECONDS = 15


@router.post("/{run_id}/sync")
async def sync(membership: MemberDep, container: ContainerDep) -> SyncView:
    """Synchronisation immédiate des parties des membres qui jouent pour cette run, sans
    attendre le worker : fin de partie, parties manquées, résultats publiés par Riot."""
    run_id = membership.run.id
    if container.redis is not None:
        free = await container.redis.set(f"sync:{run_id}", "1", nx=True, ex=SYNC_COOLDOWN_SECONDS)
        if not free:
            raise ApiError(
                429,
                "sync_cooldown",
                "Synchronisation déjà en cours, réessaie dans quelques secondes",
            )
    publisher = RedisPublisher(container.redis) if container.redis is not None else None
    tracker = Tracker(
        container.sessions, container.riot, container.runs, publisher=publisher, interactive=True
    )
    accounts = await tracker.tracked_accounts(run_id)
    if not accounts:
        raise ApiError(
            409,
            "nothing_to_sync",
            "Aucun compte à synchroniser : il faut un compte Riot lié et cette run comme run "
            "active, pendant qu'elle est en cours",
        )
    reports = [await tracker.sync(account) for account in accounts]
    return SyncView(
        accounts=len(reports),
        in_game=sum(r.in_game for r in reports),
        processed=sum(r.processed for r in reports),
        waiting=sum(r.waiting for r in reports),
    )


@router.get("/{run_id}/stats")
async def stats(membership: MemberDep, session: DbSession) -> list[MemberStats]:
    """Par joueur et par champion : parties, V/D, kills, captures, durée de vie."""
    return await run_stats(session, membership.run.id)


@router.post("/{run_id}/restart", status_code=201)
async def restart(membership: OwnerDep, session: DbSession, container: ContainerDep) -> RunSummary:
    """Relance une run terminée (mêmes membres, même ruleset, retour au starter)."""
    new_id = await container.runs.restart(membership.run.id)
    user = await session.get(User, membership.user.id)
    assert user is not None
    await session.refresh(user)
    return next(s for s in await run_summaries(session, user) if s.id == new_id)


@router.delete("/{run_id}", status_code=204)
async def delete_run(membership: OwnerDep, session: DbSession) -> None:
    """Supprime définitivement la run et son historique (membres, journal, parties,
    invitations : cascade en base). Les membres dont c'était la run active n'en ont plus."""
    await session.execute(delete(Run).where(Run.id == membership.run.id))
    await session.commit()


@router.get("/{run_id}/games")
async def list_games(
    membership: MemberDep,
    session: DbSession,
    member: uuid.UUID | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[GameView]:
    query = select(RunGame).where(RunGame.run_id == membership.run.id)
    if member is not None:
        query = query.where(RunGame.member_user_id == member)
    rows = await session.scalars(query.order_by(RunGame.event_seq.desc()).limit(limit))
    return [GameView.model_validate(g) for g in rows]


@router.get("/{run_id}/feed")
async def feed(
    membership: MemberDep,
    session: DbSession,
    after_seq: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[EffectView]:
    """Effets dans l'ordre (historique, et rattrapage après une reconnexion temps réel)."""
    rows = await session.scalars(
        select(RunEffect)
        .where(RunEffect.run_id == membership.run.id, RunEffect.event_seq > after_seq)
        .order_by(RunEffect.event_seq, RunEffect.idx)
        .limit(limit)
    )
    return [EffectView.model_validate(e) for e in rows]


@router.get("/{run_id}/events")
async def list_events(membership: MemberDep, session: DbSession) -> list[EventView]:
    """Journal de la run, corrections comprises (base des corrections manuelles)."""
    run_id = membership.run.id
    corrections: dict[int, RunEventCorrection] = {
        c.target_seq: c
        for c in await session.scalars(
            select(RunEventCorrection)
            .where(RunEventCorrection.run_id == run_id)
            .order_by(RunEventCorrection.id)
        )
    }
    events = await session.scalars(
        select(RunEvent).where(RunEvent.run_id == run_id).order_by(RunEvent.seq)
    )
    views: list[EventView] = []
    for e in events:
        correction = corrections.get(e.seq)
        views.append(
            EventView(
                seq=e.seq,
                type=e.type,
                payload=correction.payload if correction else e.payload,
                original_payload=e.payload,
                corrected=correction is not None,
                actor_user_id=correction.actor_user_id if correction else e.actor_user_id,
                reason=correction.reason if correction else e.reason,
                occurred_at=e.occurred_at,
            )
        )
    return views


# --- Invitations (owner) ------------------------------------------------------------------------


@router.post("/{run_id}/invites", status_code=201)
async def new_invite(body: InviteIn, membership: OwnerDep, session: DbSession) -> InviteCreated:
    expires = timedelta(hours=body.expires_in_hours) if body.expires_in_hours else None
    invite, code = await create_invite(
        session,
        membership.run.id,
        membership.user.id,
        max_uses=body.max_uses,
        expires_in=expires,
    )
    await session.commit()
    return InviteCreated(**InviteView.model_validate(invite).model_dump(), code=code)


@router.get("/{run_id}/invites")
async def list_invites(membership: OwnerDep, session: DbSession) -> list[InviteView]:
    rows = await session.scalars(
        select(RunInvite)
        .where(RunInvite.run_id == membership.run.id)
        .order_by(RunInvite.created_at.desc())
    )
    return [InviteView.model_validate(i) for i in rows]


@router.delete("/{run_id}/invites/{invite_id}", status_code=204)
async def revoke_invite(invite_id: uuid.UUID, membership: OwnerDep, session: DbSession) -> None:
    invite = await session.get(RunInvite, invite_id)
    if invite is None or invite.run_id != membership.run.id:
        raise ApiError(404, "invite_not_found", "Invitation introuvable")
    invite.revoked_at = utcnow()
    await session.commit()


# --- Saisie manuelle et corrections (owner) -----------------------------------------------------


@router.post("/{run_id}/manual-games", status_code=201)
async def manual_game(
    body: ManualGameIn, membership: OwnerDep, session: DbSession, container: ContainerDep
) -> RunView:
    """Saisie d'une partie que le worker n'a pas pu récupérer (journalisée avec sa raison)."""
    if await session.get(RunMember, (membership.run.id, body.member_id)) is None:
        raise ApiError(404, "member_not_found", "Ce joueur n'est pas membre de la run")
    event = GameFinished(
        member_id=str(body.member_id),
        match_id=body.match_id or f"MANUAL_{uuid.uuid4().hex[:12]}",
        champion=body.champion,
        queue_id=body.queue_id,
        win=body.win,
        remake=body.remake,
        kills=body.kills,
        manual=True,
    )
    await container.runs.submit(
        membership.run.id, event, actor_id=membership.user.id, reason=body.reason
    )
    await session.refresh(membership.run)
    return await run_view(session, membership.run, membership.user.id)


@router.post("/{run_id}/corrections/preview")
async def preview_correction(
    body: CorrectionIn, membership: OwnerDep, container: ContainerDep
) -> CorrectionPreviewView:
    preview = await container.runs.preview_correction(
        membership.run.id, body.target_seq, body.payload
    )
    return correction_view(preview)


@router.post("/{run_id}/corrections")
async def apply_correction(
    body: CorrectionApplyIn, membership: OwnerDep, container: ContainerDep
) -> CorrectionPreviewView:
    preview = await container.runs.correct(
        membership.run.id,
        body.target_seq,
        body.payload,
        actor_id=membership.user.id,
        reason=body.reason,
    )
    return correction_view(preview)
