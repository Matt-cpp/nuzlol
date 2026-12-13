"""Bouton « Synchroniser » : traitement immédiat des parties terminées d'une run."""

from __future__ import annotations

import uuid
from datetime import timedelta

import respx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.db.base import utcnow
from nuzlol.db.models import RiotAccount, Run, RunGame
from nuzlol.riot.parsing import parse_player_game
from tests.api.conftest import Login, user_id
from tests.api.test_runs_api import champions as champions  # fixture
from tests.api.test_runs_api import started_solo
from tests.riot import fixtures_data as fx

EUROPE = "https://europe.api.riotgames.com"
EUW = "https://euw1.api.riotgames.com"
KIND = "ranked_win"


async def link_fixture_player(
    sessions: async_sessionmaker[AsyncSession], owner: uuid.UUID, run_id: str
) -> None:
    """Compte Riot du joueur de la fixture ; la run commence avant sa partie."""
    started = parse_player_game(fx.match(KIND), fx.timeline(KIND), fx.player(KIND)).started_at
    async with sessions.begin() as s:
        s.add(RiotAccount(user_id=owner, puuid=fx.player(KIND), game_name="Joueur",
                          tag_line="EUW", platform="euw1", verified_at=utcnow()))  # fmt: skip
        await s.execute(
            update(Run)
            .where(Run.id == uuid.UUID(run_id))
            .values(started_at=started - timedelta(days=1))
        )


def mock_finished_game(riot_mock: respx.Router) -> None:
    match_id = fx.index()[KIND]["match_id"]
    riot_mock.get(f"{EUW}/lol/spectator/v5/active-games/by-summoner/{fx.player(KIND)}").respond(404)
    riot_mock.get(f"{EUROPE}/lol/match/v5/matches/by-puuid/{fx.player(KIND)}/ids").respond(
        200, json=[match_id]
    )
    riot_mock.get(f"{EUROPE}/lol/match/v5/matches/{match_id}").respond(200, json=fx.match(KIND))
    riot_mock.get(f"{EUROPE}/lol/match/v5/matches/{match_id}/timeline").respond(
        200, json=fx.timeline(KIND)
    )


async def test_sync_records_a_finished_game_right_away(
    login: Login,
    champions: list[int],
    riot_mock: respx.Router,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    alice = await login("alice")
    run_id, _ = await started_solo(alice)
    await link_fixture_player(sessions, user_id(alice), run_id)
    mock_finished_game(riot_mock)

    response = await alice.post(f"/api/runs/{run_id}/sync")

    assert response.status_code == 200, response.text
    assert response.json() == {"accounts": 1, "in_game": 0, "processed": 1, "waiting": 0}
    async with sessions() as s:
        games = (await s.scalars(select(RunGame))).all()
    assert [g.match_id for g in games] == [fx.index()[KIND]["match_id"]]


async def test_sync_without_linked_account_is_explained(
    login: Login,
    champions: list[int],
) -> None:
    alice = await login("alice")
    run_id, _ = await started_solo(alice)
    response = await alice.post(f"/api/runs/{run_id}/sync")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "nothing_to_sync"


async def test_only_members_can_sync(
    login: Login,
    champions: list[int],
) -> None:
    alice, mallory = await login("alice"), await login("mallory")
    run_id, _ = await started_solo(alice)
    assert (await mallory.post(f"/api/runs/{run_id}/sync")).status_code == 404
