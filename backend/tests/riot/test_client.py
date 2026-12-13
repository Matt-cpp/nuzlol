from __future__ import annotations

import httpx
import pytest
import respx

from nuzlol.riot.client import (
    ActiveGame,
    RiotAuthError,
    RiotClient,
    RiotForbidden,
    RiotUnavailable,
)
from nuzlol.riot.ratelimit import Priority

EUROPE = "https://europe.api.riotgames.com"
EUW = "https://euw1.api.riotgames.com"


class RecordingLimiter:
    def __init__(self) -> None:
        self.acquired: list[tuple[str, str, Priority]] = []
        self.limits: list[tuple[str, str, str | None, str | None]] = []
        self.blocks: list[tuple[str, str | None, float]] = []

    async def acquire(
        self, route: str, method: str, priority: Priority, timeout: float | None = None
    ) -> None:
        self.acquired.append((route, method, priority))

    async def update_limits(
        self, route: str, method: str, app_header: str | None, method_header: str | None
    ) -> None:
        self.limits.append((route, method, app_header, method_header))

    async def block(self, route: str, method: str | None, seconds: float) -> None:
        self.blocks.append((route, method, seconds))


@pytest.fixture
def mock() -> respx.Router:
    return respx.Router()


@pytest.fixture
def limiter() -> RecordingLimiter:
    return RecordingLimiter()


@pytest.fixture
async def client(mock: respx.Router, limiter: RecordingLimiter) -> RiotClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(mock.handler))
    return RiotClient(http, "RGAPI-secret", limiter=limiter, backoff=0)


async def test_account_lookup_sends_key_and_learns_limits(
    client: RiotClient, mock: respx.Router, limiter: RecordingLimiter
) -> None:
    route = mock.get(f"{EUROPE}/riot/account/v1/accounts/by-riot-id/A%20B/EUW").respond(
        200,
        json={"puuid": "p1", "gameName": "A B", "tagLine": "EUW"},
        headers={"X-App-Rate-Limit": "20:1,100:120", "X-Method-Rate-Limit": "1000:60"},
    )
    account = await client.account_by_riot_id("A B", "EUW")
    assert account is not None and account.puuid == "p1"
    assert route.calls.last.request.headers["X-Riot-Token"] == "RGAPI-secret"
    assert limiter.acquired == [("europe", "account-v1.by-riot-id", Priority.INTERACTIVE)]
    assert limiter.limits == [("europe", "account-v1.by-riot-id", "20:1,100:120", "1000:60")]


async def test_not_in_game_is_none(client: RiotClient, mock: respx.Router) -> None:
    mock.get(f"{EUW}/lol/spectator/v5/active-games/by-summoner/p1").respond(404)
    assert await client.active_game("p1") is None


async def test_active_game_parsing(client: RiotClient, mock: respx.Router) -> None:
    mock.get(f"{EUW}/lol/spectator/v5/active-games/by-summoner/p1").respond(
        200,
        json={
            "gameId": 7123,
            "platformId": "EUW1",
            "gameQueueConfigId": 420,
            "gameStartTime": 1,
            "gameLength": 60,
            "participants": [
                {"puuid": "p1", "championId": 157, "teamId": 100},
                {"puuid": None, "championId": 1, "teamId": 200},
            ],
        },
    )
    game = await client.active_game("p1")
    assert isinstance(game, ActiveGame)
    assert (game.match_id, game.queue_id, game.champion_of("p1")) == ("EUW1_7123", 420, 157)


STATUS = f"{EUW}/lol/status/v4/platform-data"


async def test_unauthorized_key(client: RiotClient, mock: respx.Router) -> None:
    mock.get(f"{EUW}/lol/summoner/v4/summoners/by-puuid/p1").respond(401)
    with pytest.raises(RiotAuthError):
        await client.summoner_by_puuid("p1")


async def test_forbidden_everywhere_means_rejected_key(
    client: RiotClient, mock: respx.Router
) -> None:
    mock.get(f"{EUW}/lol/summoner/v4/summoners/by-puuid/p1").respond(403)
    mock.get(STATUS).respond(403)
    with pytest.raises(RiotAuthError):
        await client.summoner_by_puuid("p1")


async def test_forbidden_resource_with_a_working_key(
    client: RiotClient, mock: respx.Router
) -> None:
    """Riot renvoie 403 pour certains matchs précis : la clé n'y est pour rien."""
    mock.get(f"{EUROPE}/lol/match/v5/matches/EUW1_1").respond(403)
    mock.get(STATUS).respond(200, json={})
    with pytest.raises(RiotForbidden) as info:
        await client.match("EUW1_1")
    assert not isinstance(info.value, RiotAuthError)


async def test_missing_key_fails_without_calling_riot() -> None:
    http = httpx.AsyncClient(transport=httpx.MockTransport(respx.Router().handler))
    with pytest.raises(RiotAuthError):
        await RiotClient(http, "").summoner_by_puuid("p1")


@pytest.mark.parametrize(
    ("limit_type", "blocked_method"),
    [("application", None), ("method", "match-v5.match")],
)
async def test_429_blocks_then_retries(
    client: RiotClient,
    mock: respx.Router,
    limiter: RecordingLimiter,
    limit_type: str,
    blocked_method: str | None,
) -> None:
    mock.get(f"{EUROPE}/lol/match/v5/matches/EUW1_1").mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "7", "X-Rate-Limit-Type": limit_type}),
            httpx.Response(200, json={"metadata": {"matchId": "EUW1_1"}}),
        ]
    )
    assert await client.match("EUW1_1") == {"metadata": {"matchId": "EUW1_1"}}
    assert limiter.blocks == [("europe", blocked_method, 7.0)]
    assert len(limiter.acquired) == 2


async def test_server_errors_are_retried_then_reported(
    client: RiotClient, mock: respx.Router
) -> None:
    url = f"{EUROPE}/lol/match/v5/matches/EUW1_2/timeline"
    mock.get(url).mock(side_effect=[httpx.Response(503), httpx.Response(200, json={"ok": 1})])
    assert await client.timeline("EUW1_2") == {"ok": 1}
    mock.get(url).respond(500)
    with pytest.raises(RiotUnavailable):
        await client.timeline("EUW1_2")


async def test_match_ids_query(client: RiotClient, mock: respx.Router) -> None:
    route = mock.get(f"{EUROPE}/lol/match/v5/matches/by-puuid/p1/ids").respond(
        200, json=["EUW1_3", "EUW1_2"]
    )
    assert await client.match_ids("p1", start_time=1700000000, count=5) == ["EUW1_3", "EUW1_2"]
    params = route.calls.last.request.url.params
    assert (params["startTime"], params["count"]) == ("1700000000", "5")
