from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.db.models import Champion
from nuzlol.riot.client import RiotAuthError, RiotUnavailable
from nuzlol.riot.ddragon import DDRAGON, sync_champions
from nuzlol.worker.loop import (
    IDLE,
    IN_GAME,
    RECENT,
    RECONCILE_EVERY,
    Worker,
    next_poll_delay,
)
from nuzlol.worker.tracker import TrackedAccount, retry_delay


def test_poll_delay_adapts_to_activity() -> None:
    assert next_poll_delay(True, 100.0, 100.0) == IN_GAME
    assert next_poll_delay(False, 100.0, 100.0 + 60) == RECENT
    assert next_poll_delay(False, 100.0, 100.0 + 3600) == IDLE
    assert next_poll_delay(False, None, 0.0) == IDLE


def test_retry_delay_grows_and_is_capped() -> None:
    assert [retry_delay(n).total_seconds() for n in (1, 2, 3, 10)] == [60, 120, 240, 900]


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class FakeTracker:
    def __init__(self, accounts: list[TrackedAccount]) -> None:
        self.accounts = accounts
        self.in_game: dict[uuid.UUID, bool] = {}
        self.polls: list[uuid.UUID] = []
        self.reconciles: list[uuid.UUID] = []
        self.fail_with: Exception | None = None

    async def tracked_accounts(self) -> list[TrackedAccount]:
        return list(self.accounts)

    async def poll(self, account: TrackedAccount) -> bool:
        if self.fail_with:
            raise self.fail_with
        self.polls.append(account.account_id)
        return self.in_game.get(account.account_id, False)

    async def reconcile(self, account: TrackedAccount) -> int:
        self.reconciles.append(account.account_id)
        return 0


def account() -> TrackedAccount:
    return TrackedAccount(uuid.uuid4(), "p", uuid.uuid4(), uuid.uuid4(), None)


def make_worker(tracker: FakeTracker, clock: FakeClock) -> Worker:
    return Worker(tracker=tracker, http=None, sessions=None, clock=clock)  # type: ignore[arg-type]


async def test_polling_schedule() -> None:
    a, b = account(), account()
    tracker, clock = FakeTracker([a, b]), FakeClock()
    tracker.in_game[a.account_id] = True
    worker = make_worker(tracker, clock)

    await worker.poll_tick()
    assert tracker.polls == [a.account_id, b.account_id]
    assert tracker.reconciles == [a.account_id, b.account_id]

    clock.now = IN_GAME
    await worker.poll_tick()  # a (en partie) est réinterrogé, pas b (inactif)
    assert tracker.polls[2:] == [a.account_id]

    tracker.in_game[a.account_id] = False
    clock.now = 2 * IN_GAME
    await worker.poll_tick()
    clock.now = 2 * IN_GAME + RECENT  # a vient de finir : intervalle court
    await worker.poll_tick()
    assert tracker.polls.count(a.account_id) == 4
    assert tracker.polls.count(b.account_id) == 1

    clock.now = RECONCILE_EVERY
    await worker.poll_tick()
    assert tracker.reconciles.count(a.account_id) == 2


async def test_a_failing_account_does_not_block_the_others() -> None:
    a, b = account(), account()
    tracker, clock = FakeTracker([a, b]), FakeClock()
    reconciled: list[uuid.UUID] = []

    async def reconcile(acc: TrackedAccount) -> int:
        if acc is a:
            raise RiotUnavailable("match-v5 indisponible")
        reconciled.append(acc.account_id)
        return 0

    tracker.reconcile = reconcile  # type: ignore[method-assign]
    worker = make_worker(tracker, clock)
    await worker.poll_tick()
    assert tracker.polls == [a.account_id, b.account_id]
    assert reconciled == [b.account_id]

    clock.now = 1.0  # le rattrapage raté n'est pas retenté à chaque seconde
    await worker.poll_tick()
    assert reconciled == [b.account_id]


async def test_accounts_leaving_their_run_are_dropped() -> None:
    a = account()
    tracker, clock = FakeTracker([a]), FakeClock()
    worker = make_worker(tracker, clock)
    await worker.poll_tick()
    tracker.accounts = []
    clock.now = 3600
    await worker.poll_tick()
    assert tracker.polls == [a.account_id]


async def test_expired_key_pauses_the_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    tracker, clock = FakeTracker([account()]), FakeClock()
    tracker.fail_with = RiotAuthError("403")
    worker = make_worker(tracker, clock)
    calls: list[float] = []

    async def stop_after_one(_: float) -> None:
        calls.append(clock.now)
        raise _Stop

    monkeypatch.setattr("nuzlol.worker.loop.asyncio.sleep", stop_after_one)
    with pytest.raises(_Stop):
        await worker._forever(worker.poll_tick, 1.0)  # pyright: ignore[reportPrivateUsage]
    assert worker.paused_until > clock.now


class _Stop(Exception):
    pass


# --- Data Dragon --------------------------------------------------------------------------------


def champion_json(version: str) -> dict[str, Any]:
    return {
        "version": version,
        "data": {
            "Ahri": {"key": "103", "id": "Ahri", "name": "Ahri", "image": {"full": "Ahri.png"}},
            "MonkeyKing": {
                "key": "62",
                "id": "MonkeyKing",
                "name": "Wukong",
                "image": {"full": "MonkeyKing.png"},
            },
        },
    }


async def test_data_dragon_sync(sessions: async_sessionmaker[AsyncSession]) -> None:
    mock = respx.Router()
    mock.get(f"{DDRAGON}/api/versions.json").respond(200, json=["15.24.1", "15.23.1"])
    data = mock.get(f"{DDRAGON}/cdn/15.24.1/data/fr_FR/champion.json").respond(
        200, json=champion_json("15.24.1")
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(mock.handler)) as http:
        assert await sync_champions(http, sessions) == ("15.24.1", True)
        assert await sync_champions(http, sessions) == ("15.24.1", False)
    assert data.call_count == 1
    async with sessions() as s:
        champions = (await s.scalars(select(Champion).order_by(Champion.key))).all()
    assert [(c.key, c.slug, c.name) for c in champions] == [
        (62, "MonkeyKing", "Wukong"),
        (103, "Ahri", "Ahri"),
    ]
