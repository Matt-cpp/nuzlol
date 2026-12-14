"""Périodes de pause d'un joueur dans une run."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.db.base import utcnow
from nuzlol.db.models import Run, RunMember
from nuzlol.domain.pauses import PauseError, open_pauses, pause, paused_at, resume
from nuzlol.domain.runs import RunService
from nuzlol.engine import RunKind
from tests.conftest import MakeUser
from tests.engine.harness import ruleset

Sessions = async_sessionmaker[AsyncSession]
T0 = utcnow().replace(microsecond=0)


async def new_run(
    service: RunService,
    owner: uuid.UUID,
    *,
    kind: RunKind = RunKind.SOLO,
    start: bool = True,
    others: tuple[uuid.UUID, ...] = (),
) -> uuid.UUID:
    run_id = await service.create_run(owner_id=owner, name="Run", kind=kind, ruleset=ruleset())
    for other in others:
        await service.add_member(run_id, other)
    if start:
        await service.start_run(run_id, actor_id=owner, champion_pool=[1, 2, 3, 4, 5, 6, 7, 8])
    return run_id


async def do_pause(
    sessions: Sessions, run_id: uuid.UUID, user: uuid.UUID, at: datetime = T0
) -> None:
    async with sessions.begin() as s:
        run = await s.get(Run, run_id)
        assert run is not None
        await pause(s, run, user, at)


async def do_resume(
    sessions: Sessions, run_id: uuid.UUID, user: uuid.UUID, at: datetime = T0
) -> None:
    async with sessions.begin() as s:
        run = await s.get(Run, run_id)
        assert run is not None
        await resume(s, run, user, at)


async def is_paused(
    sessions: Sessions, run_id: uuid.UUID, user: uuid.UUID, at: datetime = T0
) -> bool:
    async with sessions() as s:
        return await paused_at(s, run_id, user, at)


async def test_pause_then_resume_defines_a_closed_interval(
    sessions: Sessions, service: RunService, make_user: MakeUser
) -> None:
    alice = await make_user()
    run_id = await new_run(service, alice)
    await do_pause(sessions, run_id, alice, T0)
    async with sessions() as s:
        assert await open_pauses(s, run_id) == {alice: T0}
    await do_resume(sessions, run_id, alice, T0 + timedelta(hours=1))
    assert await is_paused(sessions, run_id, alice, T0)
    assert await is_paused(sessions, run_id, alice, T0 + timedelta(minutes=30))
    assert not await is_paused(sessions, run_id, alice, T0 + timedelta(hours=1))
    assert not await is_paused(sessions, run_id, alice, T0 - timedelta(seconds=1))
    async with sessions() as s:
        assert await open_pauses(s, run_id) == {}


async def test_open_pause_covers_everything_after_its_start(
    sessions: Sessions, service: RunService, make_user: MakeUser
) -> None:
    alice = await make_user()
    run_id = await new_run(service, alice)
    await do_pause(sessions, run_id, alice, T0)
    assert await is_paused(sessions, run_id, alice, T0 + timedelta(days=10))


async def test_cannot_pause_twice(
    sessions: Sessions, service: RunService, make_user: MakeUser
) -> None:
    alice = await make_user()
    run_id = await new_run(service, alice)
    await do_pause(sessions, run_id, alice)
    with pytest.raises(PauseError) as error:
        await do_pause(sessions, run_id, alice)
    assert error.value.code == "already_paused"


async def test_cannot_resume_without_pause(
    sessions: Sessions, service: RunService, make_user: MakeUser
) -> None:
    alice = await make_user()
    run_id = await new_run(service, alice)
    with pytest.raises(PauseError) as error:
        await do_resume(sessions, run_id, alice)
    assert error.value.code == "not_paused"


async def test_pause_requires_an_active_run(
    sessions: Sessions, service: RunService, make_user: MakeUser
) -> None:
    alice = await make_user()
    run_id = await new_run(service, alice, start=False)
    with pytest.raises(PauseError) as error:
        await do_pause(sessions, run_id, alice)
    assert error.value.code == "run_inactive"


async def test_eliminated_member_cannot_pause(
    sessions: Sessions, service: RunService, make_user: MakeUser
) -> None:
    alice = await make_user()
    run_id = await new_run(service, alice)
    async with sessions.begin() as s:
        await s.execute(update(RunMember).values(eliminated=True))
    with pytest.raises(PauseError) as error:
        await do_pause(sessions, run_id, alice)
    assert error.value.code == "member_eliminated"


async def test_pauses_are_per_player(
    sessions: Sessions, service: RunService, make_user: MakeUser
) -> None:
    alice, bob = await make_user("alice"), await make_user("bob")
    run_id = await new_run(service, alice, kind=RunKind.TEAM, others=(bob,))
    await do_pause(sessions, run_id, alice)
    assert await is_paused(sessions, run_id, alice)
    assert not await is_paused(sessions, run_id, bob)
