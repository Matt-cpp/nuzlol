"""Cycle complet du worker sur de vraies parties (Riot simulé avec les fixtures)."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.db.base import utcnow
from nuzlol.db.models import (
    IngestJob,
    IngestStatus,
    LiveGame,
    RiotAccount,
    RiotCache,
    Run,
    RunEvent,
    RunGame,
    User,
)
from nuzlol.domain.pauses import pause, resume
from nuzlol.domain.runs import RunService
from nuzlol.engine import RunKind
from nuzlol.engine.events import StarterChosen
from nuzlol.engine.state import RunStatus
from nuzlol.riot.client import RiotAuthError, RiotClient
from nuzlol.riot.parsing import parse_player_game
from nuzlol.worker.tracker import MAX_ATTEMPTS, TrackedAccount, Tracker
from tests.conftest import MakeUser
from tests.engine.harness import ruleset
from tests.riot import fixtures_data as fx

EUROPE = "https://europe.api.riotgames.com"
EUW = "https://euw1.api.riotgames.com"
Sessions = async_sessionmaker[AsyncSession]


@pytest.fixture
def riot_mock() -> respx.Router:
    return respx.Router(assert_all_called=False)


@pytest.fixture
async def tracker(
    sessions: Sessions, service: RunService, riot_mock: respx.Router
) -> AsyncIterator[Tracker]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(riot_mock.handler))
    yield Tracker(sessions, RiotClient(http, "RGAPI-test", backoff=0), service,
                  first_delay=timedelta(0))  # fmt: skip
    await http.aclose()


def match_id(kind: str) -> str:
    return fx.index()[kind]["match_id"]


def mock_live(riot_mock: respx.Router, kind: str, start_ms: int = 0) -> respx.Route:
    """Spectator renvoie la partie `kind` en cours pour le joueur suivi. `start_ms` : début de
    la partie (0, comme pendant l'écran de chargement : inconnu)."""
    info = fx.match(kind)["info"]
    return riot_mock.get(
        f"{EUW}/lol/spectator/v5/active-games/by-summoner/{fx.player(kind)}"
    ).respond(
        200,
        json={
            "gameId": int(match_id(kind).split("_")[1]),
            "platformId": "EUW1",
            "gameQueueConfigId": info["queueId"],
            "gameStartTime": start_ms,
            "participants": [
                {"puuid": p["puuid"], "championId": p["championId"], "teamId": p["teamId"]}
                for p in info["participants"]
            ],
        },
    )


def mock_offline(riot_mock: respx.Router, kind: str) -> None:
    riot_mock.get(f"{EUW}/lol/spectator/v5/active-games/by-summoner/{fx.player(kind)}").respond(404)


def mock_match(riot_mock: respx.Router, kind: str) -> tuple[respx.Route, respx.Route]:
    mid = match_id(kind)
    return (
        riot_mock.get(f"{EUROPE}/lol/match/v5/matches/{mid}").respond(200, json=fx.match(kind)),
        riot_mock.get(f"{EUROPE}/lol/match/v5/matches/{mid}/timeline").respond(
            200, json=fx.timeline(kind)
        ),
    )


def mock_history(riot_mock: respx.Router, kind: str, ids: list[str] | None = None) -> None:
    riot_mock.get(f"{EUROPE}/lol/match/v5/matches/by-puuid/{fx.player(kind)}/ids").respond(
        200, json=ids if ids is not None else [match_id(kind)]
    )


async def setup_player(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    kind: str,
    *,
    backdate: bool = True,
) -> TrackedAccount:
    """Joueur au compte vérifié (le joueur de la fixture), run solo active dont le starter
    est le champion qu'il joue dans la fixture."""
    user_id = await make_user()
    champion = fx.participant(kind)["championId"]
    async with sessions.begin() as s:
        s.add(RiotAccount(user_id=user_id, puuid=fx.player(kind), game_name="Joueur",
                          tag_line="EUW", platform="euw1", verified_at=utcnow()))  # fmt: skip
    # Sans drop : les kills réels des fixtures ne doivent pas ajouter de capture aléatoire.
    run_id = await service.create_run(
        owner_id=user_id, name="Run", kind=RunKind.SOLO, ruleset=ruleset(drops={"enabled": False})
    )
    await service.start_run(run_id, actor_id=user_id, champion_pool=[champion])
    await service.submit(run_id, StarterChosen(member_id=str(user_id), champion=champion))
    async with sessions.begin() as s:
        await s.execute(update(User).where(User.id == user_id).values(active_run_id=run_id))
        if backdate:  # la run doit avoir commencé avant la partie de la fixture
            start = parse_player_game(fx.match(kind), fx.timeline(kind), fx.player(kind)).started_at
            await s.execute(
                update(Run).where(Run.id == run_id).values(started_at=start - timedelta(days=1))
            )
    accounts = await Tracker(sessions, None, service).tracked_accounts()  # type: ignore[arg-type]
    return next(a for a in accounts if a.user_id == user_id)


async def rows(sessions: Sessions, model: type[Any], *where: Any) -> list[Any]:
    async with sessions() as s:
        return list((await s.scalars(select(model).where(*where))).all())


# --- Comptes suivis ---------------------------------------------------------------------------


async def test_only_players_with_an_active_run_are_tracked(
    sessions: Sessions, service: RunService, make_user: MakeUser, tracker: Tracker
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_win")
    idle = await make_user("idle")
    async with sessions.begin() as s:
        s.add(RiotAccount(user_id=idle, puuid="autre", game_name="x", tag_line="EUW",
                          platform="euw1", verified_at=utcnow()))  # fmt: skip
    assert [a.account_id for a in await tracker.tracked_accounts()] == [account.account_id]
    async with sessions.begin() as s:
        await s.execute(update(Run).values(status=RunStatus.FINISHED))
    assert await tracker.tracked_accounts() == []


# --- Cycle complet ------------------------------------------------------------------------------


async def test_detect_finish_and_ingest_a_win(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_win")
    mock_live(riot_mock, "ranked_win")
    assert await tracker.poll(account) is True
    (live,) = await rows(sessions, LiveGame)
    assert (live.match_id, live.run_id) == (match_id("ranked_win"), account.run_id)
    state, _ = await service.load(account.run_id)
    pending = state.members[str(account.user_id)].pending[match_id("ranked_win")]
    assert pending.live and pending.ordinal == 1

    events_before = len(await rows(sessions, RunEvent))
    assert await tracker.poll(account) is True  # même partie : rien de nouveau
    assert len(await rows(sessions, RunEvent)) == events_before

    mock_offline(riot_mock, "ranked_win")
    match_route, timeline_route = mock_match(riot_mock, "ranked_win")
    assert await tracker.poll(account) is False
    (job,) = await rows(sessions, IngestJob)
    assert (job.match_id, job.status) == (match_id("ranked_win"), IngestStatus.PENDING)

    assert await tracker.process_due() == 1
    (game,) = await rows(sessions, RunGame)
    expected = parse_player_game(fx.match("ranked_win"), fx.timeline("ranked_win"),
                                 fx.player("ranked_win"))  # fmt: skip
    assert (game.status, game.win, game.live) == ("valid", True, True)
    assert game.kills == {str(c): n for c, n in expected.kills.items()}
    assert game.occurred_at == expected.ended_at
    assert (await rows(sessions, IngestJob))[0].status is IngestStatus.DONE
    assert len(await rows(sessions, RiotCache)) == 2

    # Rejouer le job : idempotent, et le cache évite de rappeler Riot.
    async with sessions.begin() as s:
        await s.execute(update(IngestJob).values(status=IngestStatus.PENDING))
    assert await tracker.process_due() == 1
    assert len(await rows(sessions, RunGame)) == 1
    assert (await rows(sessions, IngestJob))[0].last_error == "already_processed"
    assert match_route.call_count == timeline_route.call_count == 1


async def test_loss_found_by_reconciliation_ends_the_run(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_loss")
    mock_history(riot_mock, "ranked_loss")
    mock_match(riot_mock, "ranked_loss")
    assert await tracker.reconcile(account) == 1
    assert await tracker.reconcile(account) == 0  # déjà connu
    await tracker.process_due()
    (game,) = await rows(sessions, RunGame)
    assert (game.win, game.live, game.status) == (False, False, "valid")
    (run,) = await rows(sessions, Run)
    assert run.status is RunStatus.FINISHED


async def test_uncounted_queue_is_recorded_as_ignored(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "uncounted_queue")
    mock_history(riot_mock, "uncounted_queue")
    mock_match(riot_mock, "uncounted_queue")
    await tracker.reconcile(account)
    await tracker.process_due()
    (game,) = await rows(sessions, RunGame)
    assert (game.status, game.reason) == ("ignored", "queue_not_counted")


async def test_game_played_before_the_run_is_skipped(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_win", backdate=False)
    mock_history(riot_mock, "ranked_win")
    mock_match(riot_mock, "ranked_win")
    await tracker.reconcile(account)
    await tracker.process_due()
    assert await rows(sessions, RunGame) == []
    assert (await rows(sessions, IngestJob))[0].last_error == "before_run"


async def test_match_not_yet_published_is_retried_then_cancelled(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_win")
    mock_live(riot_mock, "ranked_win")
    await tracker.poll(account)
    mock_offline(riot_mock, "ranked_win")
    await tracker.poll(account)
    riot_mock.get(f"{EUROPE}/lol/match/v5/matches/{match_id('ranked_win')}").respond(404)

    await tracker.process_due()
    (job,) = await rows(sessions, IngestJob)
    assert (job.status, job.attempts, job.last_error) == (IngestStatus.PENDING, 1, "not_yet")
    assert job.next_attempt_at > utcnow()
    assert await tracker.process_due() == 0  # pas encore l'heure

    async with sessions.begin() as s:
        await s.execute(
            update(IngestJob).values(attempts=MAX_ATTEMPTS - 1, next_attempt_at=utcnow())
        )
    await tracker.process_due()
    assert (await rows(sessions, IngestJob))[0].status is IngestStatus.FAILED
    (game,) = await rows(sessions, RunGame)
    assert (game.status, game.reason) == ("cancelled", "match_not_found")
    state, _ = await service.load(account.run_id)
    assert state.members[str(account.user_id)].pending == {}


async def test_detected_game_stays_with_the_run_chosen_at_detection(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_win")
    mock_live(riot_mock, "ranked_win")
    await tracker.poll(account)
    other = await service.create_run(
        owner_id=account.user_id, name="Autre", kind=RunKind.SOLO, ruleset=ruleset()
    )
    async with sessions.begin() as s:
        await s.execute(update(User).values(active_run_id=other))
    mock_offline(riot_mock, "ranked_win")
    await tracker.poll(account)
    (job,) = await rows(sessions, IngestJob)
    assert job.run_id == account.run_id


async def test_expired_key_stops_ingestion_without_losing_the_job(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_win")
    mock_history(riot_mock, "ranked_win")
    await tracker.reconcile(account)
    riot_mock.get(f"{EUROPE}/lol/match/v5/matches/{match_id('ranked_win')}").respond(403)
    riot_mock.get(f"{EUW}/lol/status/v4/platform-data").respond(403)
    with pytest.raises(RiotAuthError):
        await tracker.process_due()
    (job,) = await rows(sessions, IngestJob)
    assert (job.status, job.attempts) == (IngestStatus.PENDING, 0)


async def test_match_forbidden_by_riot_is_dropped_without_pausing(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    slow_tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    """Riot refuse (403) un match précis alors que la clé marche : le job échoue tout de
    suite, la partie est annulée, et la synchronisation ne signale pas une clé invalide."""
    account = await setup_player(sessions, service, make_user, "ranked_win")
    mock_live(riot_mock, "ranked_win")
    await slow_tracker.poll(account)
    mock_offline(riot_mock, "ranked_win")
    mock_history(riot_mock, "ranked_win")
    riot_mock.get(f"{EUROPE}/lol/match/v5/matches/{match_id('ranked_win')}").respond(403)
    riot_mock.get(f"{EUW}/lol/status/v4/platform-data").respond(200, json={})

    report = await slow_tracker.sync(account)

    assert (report.processed, report.waiting) == (1, 0)
    (job,) = await rows(sessions, IngestJob)
    assert (job.status, job.last_error) == (IngestStatus.FAILED, "riot_forbidden")
    (game,) = await rows(sessions, RunGame)
    assert game.status == "cancelled"
    state, _ = await service.load(account.run_id)
    assert state.members[str(account.user_id)].pending == {}


async def test_reconciled_games_are_processed_oldest_first(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_win")
    newest_first = ["EUW1_30", "EUW1_20", "EUW1_10"]
    mock_history(riot_mock, "ranked_win", newest_first)
    for mid in newest_first:
        riot_mock.get(f"{EUROPE}/lol/match/v5/matches/{mid}").respond(404)
    await tracker.reconcile(account)
    order: list[str] = []
    for _ in newest_first:
        async with sessions() as s:
            job = await s.scalar(
                select(IngestJob)
                .where(IngestJob.status == IngestStatus.PENDING)
                .order_by(IngestJob.next_attempt_at, IngestJob.id)
            )
        assert job is not None
        order.append(job.match_id)
        await tracker.process_due(limit=1)
    assert order == ["EUW1_10", "EUW1_20", "EUW1_30"]


class RecordingPresence:
    def __init__(self) -> None:
        self.runs: list[uuid.UUID] = []

    async def presence(self, run_id: uuid.UUID) -> None:
        self.runs.append(run_id)


async def test_presence_is_published_when_a_game_starts_and_ends(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_win")
    presence = RecordingPresence()
    tracker._publisher = presence  # pyright: ignore[reportPrivateUsage]
    mock_live(riot_mock, "ranked_win")
    await tracker.poll(account)
    await tracker.poll(account)  # toujours la même partie : pas de nouvelle notification
    mock_offline(riot_mock, "ranked_win")
    await tracker.poll(account)
    assert presence.runs == [account.run_id, account.run_id]


async def test_recover_interrupted_jobs(sessions: Sessions, tracker: Tracker) -> None:
    async with sessions.begin() as s:
        s.add(IngestJob(puuid="p", match_id="EUW1_1", status=IngestStatus.RUNNING))
    await tracker.recover_interrupted()
    async with sessions() as s:
        count = await s.scalar(select(func.count()).where(IngestJob.status == IngestStatus.PENDING))
    assert count == 1


async def test_job_without_run_is_closed(sessions: Sessions, tracker: Tracker) -> None:
    async with sessions.begin() as s:
        s.add(IngestJob(puuid="p", match_id="EUW1_1", run_id=None))
    await tracker.process_due()
    (job,) = await rows(sessions, IngestJob)
    assert (job.status, job.last_error) == (IngestStatus.DONE, "no_run")


# --- Synchronisation manuelle -------------------------------------------------------------------


@pytest.fixture
async def slow_tracker(
    sessions: Sessions, service: RunService, riot_mock: respx.Router
) -> AsyncIterator[Tracker]:
    """Tracker avec le vrai délai avant la première ingestion (`FIRST_INGEST_DELAY`)."""
    http = httpx.AsyncClient(transport=httpx.MockTransport(riot_mock.handler))
    yield Tracker(sessions, RiotClient(http, "RGAPI-test", backoff=0), service)
    await http.aclose()


async def test_sync_ingests_a_finished_game_without_waiting(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    slow_tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_win")
    mock_live(riot_mock, "ranked_win")
    await slow_tracker.poll(account)
    mock_offline(riot_mock, "ranked_win")
    mock_history(riot_mock, "ranked_win")
    mock_match(riot_mock, "ranked_win")

    report = await slow_tracker.sync(account)

    assert (report.in_game, report.processed, report.waiting) == (False, 1, 0)
    (live,) = await rows(sessions, LiveGame)
    assert live.ended_at is not None
    (game,) = await rows(sessions, RunGame)
    assert (game.status, game.win) == ("valid", True)
    assert (await rows(sessions, IngestJob))[0].status is IngestStatus.DONE


async def test_sync_finds_games_spectator_missed(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    slow_tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_loss")
    mock_offline(riot_mock, "ranked_loss")
    mock_history(riot_mock, "ranked_loss")
    mock_match(riot_mock, "ranked_loss")
    report = await slow_tracker.sync(account)
    assert report.processed == 1
    (game,) = await rows(sessions, RunGame)
    assert game.win is False


async def test_sync_does_not_use_up_the_retries_of_an_unpublished_match(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    slow_tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_win")
    mock_live(riot_mock, "ranked_win")
    await slow_tracker.poll(account)
    mock_offline(riot_mock, "ranked_win")
    mock_history(riot_mock, "ranked_win", ids=[])  # match-v5 ne la connaît pas encore
    riot_mock.get(f"{EUROPE}/lol/match/v5/matches/{match_id('ranked_win')}").respond(404)

    for _ in range(MAX_ATTEMPTS + 1):
        report = await slow_tracker.sync(account)
        assert (report.processed, report.waiting) == (0, 1)
    (job,) = await rows(sessions, IngestJob)
    assert (job.status, job.attempts, job.last_error) == (IngestStatus.PENDING, 0, "not_yet")
    assert await rows(sessions, RunGame) == []


async def test_anonymized_player_game_end_is_still_detected(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    """Spectator peut masquer le PUUID d'un joueur : la partie est suivie sans son champion,
    puis traitée normalement à sa fin."""
    account = await setup_player(sessions, service, make_user, "ranked_win")
    route = mock_live(riot_mock, "ranked_win")
    payload = json.loads(route.return_value.content)  # type: ignore[union-attr]
    for p in payload["participants"]:
        p["puuid"] = None
    route.respond(200, json=payload)

    assert await tracker.poll(account) is True
    (live,) = await rows(sessions, LiveGame)
    assert live.ended_at is None
    state, _ = await service.load(account.run_id)
    assert state.members[str(account.user_id)].pending == {}  # type inconnu pour l'instant

    mock_offline(riot_mock, "ranked_win")
    mock_match(riot_mock, "ranked_win")
    assert await tracker.poll(account) is False
    assert await tracker.process_due() == 1
    (game,) = await rows(sessions, RunGame)
    assert (game.status, game.win, game.live) == ("valid", True, False)


# --- Pause ------------------------------------------------------------------------------------


def game_start(kind: str) -> datetime:
    return parse_player_game(fx.match(kind), fx.timeline(kind), fx.player(kind)).started_at


async def add_pause(
    sessions: Sessions, account: TrackedAccount, start: datetime, end: datetime | None = None
) -> None:
    async with sessions.begin() as s:
        run = await s.get(Run, account.run_id)
        assert run is not None
        await pause(s, run, account.user_id, start)
        if end is not None:
            await resume(s, run, account.user_id, end)


async def test_game_started_during_a_pause_is_not_counted(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_win")
    start = game_start("ranked_win")
    await add_pause(sessions, account, start - timedelta(minutes=1), start + timedelta(hours=2))
    mock_history(riot_mock, "ranked_win")
    mock_match(riot_mock, "ranked_win")
    await tracker.reconcile(account)
    await tracker.process_due()
    assert await rows(sessions, RunGame) == []
    (job,) = await rows(sessions, IngestJob)
    assert (job.status, job.last_error) == (IngestStatus.DONE, "paused")


async def test_game_started_before_the_pause_counts(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_win")
    await add_pause(sessions, account, game_start("ranked_win") + timedelta(minutes=1))
    mock_history(riot_mock, "ranked_win")
    mock_match(riot_mock, "ranked_win")
    await tracker.reconcile(account)
    await tracker.process_due()
    (game,) = await rows(sessions, RunGame)
    assert game.status == "valid"


async def test_new_game_is_not_detected_while_paused(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_win")
    await add_pause(sessions, account, utcnow() - timedelta(minutes=1))
    events_before = len(await rows(sessions, RunEvent))
    mock_live(riot_mock, "ranked_win")
    assert await tracker.poll(account) is True
    assert await rows(sessions, LiveGame) == []
    assert len(await rows(sessions, RunEvent)) == events_before


async def test_game_started_during_pause_still_running_after_resume_is_not_detected(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    account = await setup_player(sessions, service, make_user, "ranked_win")
    start = game_start("ranked_win")
    await add_pause(sessions, account, start - timedelta(minutes=1), start + timedelta(minutes=1))
    events_before = len(await rows(sessions, RunEvent))
    mock_live(riot_mock, "ranked_win", start_ms=int(start.timestamp() * 1000))
    assert await tracker.poll(account) is True
    assert await rows(sessions, LiveGame) == []
    assert len(await rows(sessions, RunEvent)) == events_before


async def test_pending_game_found_inside_a_pause_is_cancelled(
    sessions: Sessions,
    service: RunService,
    make_user: MakeUser,
    tracker: Tracker,
    riot_mock: respx.Router,
) -> None:
    """Partie déjà détectée dont le début tombe finalement dans une pause : annulée, pour ne
    pas rester en attente (elle fausserait le rang des parties suivantes)."""
    account = await setup_player(sessions, service, make_user, "ranked_win")
    mock_live(riot_mock, "ranked_win")
    assert await tracker.poll(account) is True
    start = game_start("ranked_win")
    await add_pause(sessions, account, start - timedelta(minutes=1), start + timedelta(minutes=1))

    mock_offline(riot_mock, "ranked_win")
    mock_match(riot_mock, "ranked_win")
    assert await tracker.poll(account) is False
    assert await tracker.process_due() == 1
    (game,) = await rows(sessions, RunGame)
    assert (game.status, game.reason) == ("cancelled", "paused")
    state, _ = await service.load(account.run_id)
    assert state.members[str(account.user_id)].pending == {}
