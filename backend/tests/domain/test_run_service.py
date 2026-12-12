from __future__ import annotations

import asyncio
import hashlib
import uuid
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.db.models import (
    Champion,
    MemberRole,
    RosterEntry,
    Run,
    RunEffect,
    RunEvent,
    RunEventCorrection,
    RunGame,
    RunMember,
    User,
)
from nuzlol.domain.publisher import RecordingPublisher
from nuzlol.domain.runs import NotFound, RunService
from nuzlol.engine import AlreadyProcessed, RuleViolation, RunKind
from nuzlol.engine.events import (
    GameCancelled,
    GameDetected,
    GameFinished,
    StarterChosen,
)
from nuzlol.engine.state import RunStatus
from tests.conftest import MakeUser
from tests.engine.harness import ruleset

POOL = list(range(1, 41))
Sessions = async_sessionmaker[AsyncSession]


async def solo_run(
    service: RunService, make_user: MakeUser, **sections: dict[str, Any]
) -> tuple[uuid.UUID, uuid.UUID, int]:
    user_id = await make_user()
    run_id = await service.create_run(
        owner_id=user_id, name="Run test", kind=RunKind.SOLO, ruleset=ruleset(**sections)
    )
    await service.start_run(run_id, actor_id=user_id, champion_pool=POOL)
    state, _ = await service.load(run_id)
    offer = state.members[str(user_id)].starter_offer
    assert offer
    await service.submit(
        run_id, StarterChosen(member_id=str(user_id), champion=offer[0]), actor_id=user_id
    )
    return run_id, user_id, offer[0]


def finished(
    user_id: uuid.UUID, champion: int, match: str, *, win: bool, **kw: Any
) -> GameFinished:
    return GameFinished(
        member_id=str(user_id), match_id=match, champion=champion, queue_id=420, win=win, **kw
    )


async def count(sessions: Sessions, model: type[Any], run_id: uuid.UUID) -> int:
    async with sessions() as s:
        return int(await s.scalar(select(func.count()).where(model.run_id == run_id)) or 0)


async def snapshot(sessions: Sessions, run_id: uuid.UUID) -> dict[str, Any]:
    """Tout ce que les projections exposent, pour comparer avant/après reconstruction."""
    async with sessions() as s:
        run = await s.get(Run, run_id)
        assert run
        roster = await s.scalars(select(RosterEntry).where(RosterEntry.run_id == run_id))
        games = await s.scalars(select(RunGame).where(RunGame.run_id == run_id))
        effects = await s.scalars(select(RunEffect).where(RunEffect.run_id == run_id))
        members = await s.scalars(select(RunMember).where(RunMember.run_id == run_id))
        return {
            "state": run.state,
            "status": run.status,
            "roster": sorted((r.champion_key, r.status, r.source, r.died_match_id) for r in roster),
            "games": sorted(
                (g.match_id, g.status, g.win, g.game_type, g.ordinal, g.event_seq) for g in games
            ),
            "effects": sorted((e.event_seq, e.idx, e.type) for e in effects),
            "eliminated": sorted((str(m.user_id), m.eliminated) for m in members),
        }


# --- Création et lancement -----------------------------------------------------------------------


async def test_create_run_freezes_ruleset_and_adds_owner(
    service: RunService, make_user: MakeUser, sessions: Sessions, publisher: RecordingPublisher
) -> None:
    user_id = await make_user()
    rules = ruleset(game_type={"capture_every": 4})
    run_id = await service.create_run(
        owner_id=user_id, name="Ma run", kind=RunKind.SOLO, ruleset=rules
    )
    async with sessions() as s:
        run = await s.get(Run, run_id)
        assert run
        assert run.status is RunStatus.LOBBY
        assert run.ruleset_snapshot == rules.to_dict()
        assert run.seed_commitment == hashlib.sha256(run.seed).hexdigest()
        member = await s.get(RunMember, (run_id, user_id))
        assert member and member.role is MemberRole.OWNER
        event = await s.scalar(select(RunEvent).where(RunEvent.run_id == run_id))
        assert event and (event.seq, event.type) == (1, "member_joined")
    assert publisher.messages[0][:2] == (run_id, 1)


async def test_start_run_uses_the_champion_table(
    service: RunService, make_user: MakeUser, sessions: Sessions
) -> None:
    async with sessions.begin() as s:
        for key in (1, 2, 3, 4, 5):
            s.add(Champion(key=key, slug=f"c{key}", name=f"C{key}", image="x", ddragon_version="1"))
    user_id = await make_user()
    run_id = await service.create_run(
        owner_id=user_id, name="r", kind=RunKind.SOLO, ruleset=ruleset()
    )
    await service.start_run(run_id, actor_id=user_id)
    state, _ = await service.load(run_id)
    assert state.champion_pool == [1, 2, 3, 4, 5]


async def test_starter_is_projected_in_the_roster(
    service: RunService, make_user: MakeUser, sessions: Sessions
) -> None:
    run_id, _, starter = await solo_run(service, make_user)
    async with sessions() as s:
        run = await s.get(Run, run_id)
        assert run and run.status is RunStatus.ACTIVE and run.started_at is not None
        rows = (await s.scalars(select(RosterEntry).where(RosterEntry.run_id == run_id))).all()
        assert [(r.champion_key, r.status, r.source) for r in rows] == [
            (starter, "alive", "starter")
        ]


async def test_unowned_list_from_profile_is_used_at_join(
    service: RunService, make_user: MakeUser
) -> None:
    user_id = await make_user(unowned=[1, 2, 3])
    run_id = await service.create_run(
        owner_id=user_id, name="r", kind=RunKind.SOLO, ruleset=ruleset()
    )
    await service.start_run(run_id, actor_id=user_id, champion_pool=[1, 2, 3, 4])
    state, _ = await service.load(run_id)
    assert state.members[str(user_id)].starter_offer == [4]


async def test_team_members_and_solo_limit(
    service: RunService, make_user: MakeUser, sessions: Sessions
) -> None:
    alice, bob, carol = await make_user("alice"), await make_user("bob"), await make_user("carol")
    team = await service.create_run(owner_id=alice, name="t", kind=RunKind.TEAM, ruleset=ruleset())
    await service.add_member(team, bob)
    solo = await service.create_run(owner_id=alice, name="s", kind=RunKind.SOLO, ruleset=ruleset())
    with pytest.raises(RuleViolation):
        await service.add_member(solo, carol)
    async with sessions() as s:
        member = await s.get(RunMember, (team, bob))
        assert member and member.role is MemberRole.MEMBER
        assert await s.get(RunMember, (solo, carol)) is None


async def test_unknown_run_or_user(service: RunService, make_user: MakeUser) -> None:
    with pytest.raises(NotFound):
        await service.create_run(
            owner_id=uuid.uuid4(), name="r", kind=RunKind.SOLO, ruleset=ruleset()
        )
    with pytest.raises(NotFound):
        await service.load(uuid.uuid4())


# --- Parties ---------------------------------------------------------------------------------


async def test_lost_game_is_projected_and_ends_the_run(
    service: RunService, make_user: MakeUser, sessions: Sessions
) -> None:
    run_id, user_id, starter = await solo_run(service, make_user)
    await service.submit(run_id, finished(user_id, starter, "EUW1_1", win=False))
    async with sessions() as s:
        run = await s.get(Run, run_id)
        assert run and run.status is RunStatus.FINISHED
        assert run.end_reason == "all_members_eliminated" and run.ended_at is not None
        game = await s.scalar(select(RunGame).where(RunGame.run_id == run_id))
        assert game and (game.status, game.win, game.ordinal, game.game_type) == (
            "valid",
            False,
            1,
            "classic",
        )
        entry = await s.scalar(select(RosterEntry).where(RosterEntry.run_id == run_id))
        assert entry and (entry.status, entry.died_match_id) == ("dead", "EUW1_1")
        member = await s.get(RunMember, (run_id, user_id))
        assert member and member.eliminated


async def test_refused_event_writes_nothing(
    service: RunService, make_user: MakeUser, sessions: Sessions
) -> None:
    run_id, user_id, starter = await solo_run(service, make_user)
    before = await snapshot(sessions, run_id)
    events_before = await count(sessions, RunEvent, run_id)
    with pytest.raises(RuleViolation):
        await service.submit(run_id, StarterChosen(member_id=str(user_id), champion=starter))
    assert await snapshot(sessions, run_id) == before
    assert await count(sessions, RunEvent, run_id) == events_before


async def test_same_match_is_never_applied_twice(
    service: RunService, make_user: MakeUser, sessions: Sessions
) -> None:
    run_id, user_id, starter = await solo_run(service, make_user)
    event = finished(user_id, starter, "EUW1_7", win=True)
    await service.submit(run_id, event)
    with pytest.raises(AlreadyProcessed):
        await service.submit(run_id, event)
    assert await count(sessions, RunGame, run_id) == 1


async def test_concurrent_submissions_are_serialized(
    service: RunService, make_user: MakeUser, sessions: Sessions
) -> None:
    run_id, user_id, starter = await solo_run(service, make_user)
    detections = [
        GameDetected(member_id=str(user_id), match_id=f"EUW1_{i}", champion=starter, queue_id=420)
        for i in range(10)
    ]
    await asyncio.gather(*(service.submit(run_id, e) for e in detections))
    state, _ = await service.load(run_id)
    pending = state.members[str(user_id)].pending
    assert len(pending) == 10
    assert sorted(p.ordinal for p in pending.values()) == list(range(1, 11))
    async with sessions() as s:
        seqs = (await s.scalars(select(RunEvent.seq).where(RunEvent.run_id == run_id))).all()
    assert sorted(seqs) == list(range(1, len(seqs) + 1))


async def test_unowned_list_update_propagates_to_open_runs(
    service: RunService, make_user: MakeUser, sessions: Sessions
) -> None:
    run_id, user_id, _starter = await solo_run(service, make_user)
    ended_id = await service.create_run(
        owner_id=user_id, name="finie", kind=RunKind.SOLO, ruleset=ruleset()
    )
    await service.start_run(ended_id, actor_id=user_id, champion_pool=[5])
    await service.submit(ended_id, StarterChosen(member_id=str(user_id), champion=5))
    await service.submit(ended_id, finished(user_id, 5, "EUW1_9", win=False))
    ended_events = await count(sessions, RunEvent, ended_id)

    await service.set_unowned_champions(user_id, [9, 8, 9])

    state, _ = await service.load(run_id)
    assert state.members[str(user_id)].unowned == {8, 9}
    assert await count(sessions, RunEvent, ended_id) == ended_events
    async with sessions() as s:
        user = await s.get(User, user_id)
        assert user and user.unowned_champions == [8, 9]


# --- Reconstruction et corrections -----------------------------------------------------------


async def play_some_games(service: RunService, run_id: uuid.UUID, user_id: uuid.UUID) -> None:
    for i in range(12):
        state, _ = await service.load(run_id)
        alive = state.members[str(user_id)].alive
        if not alive:
            return
        kills = {(i * 7) % 39 + 1: 1 + i % 3, (i * 11) % 39 + 1: 2}
        champion = alive[i % len(alive)]
        match = f"EUW1_{100 + i}"
        await service.submit(
            run_id,
            GameDetected(member_id=str(user_id), match_id=match, champion=champion, queue_id=420),
        )
        await service.submit(
            run_id, finished(user_id, champion, match, win=i % 3 != 2, kills=kills)
        )


async def test_rebuild_reproduces_state_and_projections(
    service: RunService, make_user: MakeUser, sessions: Sessions
) -> None:
    run_id, user_id, _ = await solo_run(service, make_user, drops={"chance_per_kill": 0.2})
    await play_some_games(service, run_id, user_id)
    before = await snapshot(sessions, run_id)
    assert await service.rebuild(run_id) == []
    assert await snapshot(sessions, run_id) == before


async def test_correction_preview_then_apply(
    service: RunService, make_user: MakeUser, sessions: Sessions, publisher: RecordingPublisher
) -> None:
    run_id, user_id, starter = await solo_run(service, make_user)
    applied = await service.submit(run_id, finished(user_id, starter, "EUW1_1", win=True))
    before = await snapshot(sessions, run_id)

    corrected = finished(user_id, starter, "EUW1_1", win=False).model_dump(mode="json")
    preview = await service.preview_correction(run_id, applied.seq, corrected)
    assert preview.has_changes
    assert preview.status_after is RunStatus.FINISHED
    (diff,) = preview.members
    assert (diff.alive_before, diff.dead_after, diff.eliminated_after) == (
        [starter],
        [starter],
        True,
    )
    assert await snapshot(sessions, run_id) == before  # aperçu : rien n'est écrit

    owner = user_id
    await service.correct(
        run_id, applied.seq, corrected, actor_id=owner, reason="Défaite mal détectée"
    )
    after = await snapshot(sessions, run_id)
    assert after["status"] is RunStatus.FINISHED
    assert after["games"][0][2] is False
    async with sessions() as s:
        correction = await s.scalar(
            select(RunEventCorrection).where(RunEventCorrection.run_id == run_id)
        )
        assert correction and (correction.target_seq, correction.actor_user_id) == (
            applied.seq,
            owner,
        )
        assert correction.reason == "Défaite mal détectée"
        # Le journal d'origine n'est jamais modifié.
        original = await s.scalar(
            select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.seq == applied.seq)
        )
        assert original and original.payload["win"] is True
    assert publisher.messages[-1] == (run_id, None, [])
    # Une reconstruction ultérieure tient compte de la correction.
    await service.rebuild(run_id)
    assert await snapshot(sessions, run_id) == after


async def test_voiding_a_game_revives_the_run(
    service: RunService, make_user: MakeUser, sessions: Sessions
) -> None:
    run_id, user_id, starter = await solo_run(service, make_user)
    applied = await service.submit(run_id, finished(user_id, starter, "EUW1_1", win=False))
    await service.correct(run_id, applied.seq, None, actor_id=user_id, reason="Partie de test")
    state, _ = await service.load(run_id)
    assert state.status is RunStatus.ACTIVE
    assert state.members[str(user_id)].alive == [starter]
    assert await count(sessions, RunGame, run_id) == 0


async def test_cascading_correction_reports_skipped_events(
    service: RunService, make_user: MakeUser
) -> None:
    run_id, user_id, starter = await solo_run(service, make_user)
    detected = await service.submit(
        run_id,
        GameDetected(member_id=str(user_id), match_id="EUW1_5", champion=starter, queue_id=420),
    )
    cancelled = await service.submit(
        run_id, GameCancelled(member_id=str(user_id), match_id="EUW1_5", reason="timeout")
    )
    preview = await service.preview_correction(run_id, detected.seq, None)
    assert [(s.seq, s.code) for s in preview.skipped] == [(cancelled.seq, "not_pending")]


@pytest.mark.parametrize("case", ["starter", "other_match", "no_reason", "unknown_seq"])
async def test_refused_corrections(service: RunService, make_user: MakeUser, case: str) -> None:
    run_id, user_id, starter = await solo_run(service, make_user)
    game = await service.submit(run_id, finished(user_id, starter, "EUW1_1", win=True))
    other = finished(user_id, starter, "EUW1_2", win=True).model_dump(mode="json")
    if case == "starter":
        with pytest.raises(RuleViolation, match="partie"):
            await service.correct(run_id, 3, None, actor_id=user_id, reason="x")
    elif case == "other_match":
        with pytest.raises(RuleViolation, match="même match"):
            await service.correct(run_id, game.seq, other, actor_id=user_id, reason="x")
    elif case == "no_reason":
        with pytest.raises(RuleViolation, match="justifiée"):
            await service.correct(run_id, game.seq, None, actor_id=user_id, reason="  ")
    else:
        with pytest.raises(NotFound):
            await service.preview_correction(run_id, 999, None)
