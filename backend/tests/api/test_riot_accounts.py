from __future__ import annotations

from datetime import timedelta

import respx
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.db.base import utcnow
from nuzlol.db.models import RiotVerification
from tests.api.conftest import Login

ACCOUNT_URL = (
    "https://europe.api.riotgames.com/riot/account/v1/accounts/by-riot-id/Ma%C3%AEtre%20Yi/EUW"
)
PUUID = "puuid-123"
SUMMONER_URL = f"https://euw1.api.riotgames.com/lol/summoner/v4/summoners/by-puuid/{PUUID}"


def mock_account(riot_mock: respx.Router, icon: int = 29) -> respx.Route:
    riot_mock.get(ACCOUNT_URL).respond(
        200, json={"puuid": PUUID, "gameName": "Maître Yi", "tagLine": "EUW"}
    )
    return riot_mock.get(SUMMONER_URL).respond(
        200, json={"puuid": PUUID, "profileIconId": icon, "summonerLevel": 321}
    )


def set_icon(route: respx.Route, icon: int) -> None:
    route.respond(200, json={"puuid": PUUID, "profileIconId": icon, "summonerLevel": 321})


async def test_link_account_with_icon_proof(login: Login, riot_mock: respx.Router) -> None:
    client = await login("alice")
    summoner = mock_account(riot_mock, icon=7)
    started = await client.post(
        "/api/riot-accounts/verifications", json={"riot_id": "Maître Yi #EUW"}
    )
    assert started.status_code == 201, started.text
    body = started.json()
    expected = body["expected_icon_id"]
    assert expected != 7 and 0 <= expected <= 28
    assert (body["game_name"], body["tag_line"]) == ("Maître Yi", "EUW")

    check_url = f"/api/riot-accounts/verifications/{body['id']}/check"
    refused = await client.post(check_url)
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "icon_mismatch"

    set_icon(summoner, expected)
    linked = await client.post(check_url)
    assert linked.status_code == 200, linked.text
    assert linked.json()["summoner_level"] == 321
    me = (await client.get("/api/me")).json()
    assert [a["puuid"] for a in me["riot_accounts"]] == [PUUID]
    # Une vérification réussie ne peut pas resservir.
    assert (await client.post(check_url)).json()["error"]["code"] == "verification_closed"


async def test_proving_ownership_transfers_the_account(
    login: Login, riot_mock: respx.Router
) -> None:
    alice, bob = await login("alice"), await login("bob")
    summoner = mock_account(riot_mock, icon=29)
    for client in (alice, bob):
        set_icon(summoner, 29)
        started = (
            await client.post("/api/riot-accounts/verifications", json={"riot_id": "Maître Yi#EUW"})
        ).json()
        set_icon(summoner, started["expected_icon_id"])
        check = f"/api/riot-accounts/verifications/{started['id']}/check"
        assert (await client.post(check)).status_code == 200
    assert (await alice.get("/api/me")).json()["riot_accounts"] == []
    assert len((await bob.get("/api/me")).json()["riot_accounts"]) == 1


async def test_someone_else_cannot_complete_my_verification(
    login: Login, riot_mock: respx.Router
) -> None:
    alice, mallory = await login("alice"), await login("mallory")
    mock_account(riot_mock)
    started = (
        await alice.post("/api/riot-accounts/verifications", json={"riot_id": "Maître Yi#EUW"})
    ).json()
    response = await mallory.post(f"/api/riot-accounts/verifications/{started['id']}/check")
    assert response.status_code == 404


async def test_expired_verification(
    login: Login, riot_mock: respx.Router, sessions: async_sessionmaker[AsyncSession]
) -> None:
    client = await login("alice")
    mock_account(riot_mock)
    started = (
        await client.post("/api/riot-accounts/verifications", json={"riot_id": "Maître Yi#EUW"})
    ).json()
    async with sessions.begin() as s:
        await s.execute(update(RiotVerification).values(expires_at=utcnow() - timedelta(minutes=1)))
    response = await client.post(f"/api/riot-accounts/verifications/{started['id']}/check")
    assert response.json()["error"]["code"] == "verification_expired"


async def test_riot_errors_are_explained(login: Login, riot_mock: respx.Router) -> None:
    client = await login("alice")
    bad = await client.post("/api/riot-accounts/verifications", json={"riot_id": "sans-tag"})
    assert bad.json()["error"]["code"] == "invalid_riot_id"

    riot_mock.get(ACCOUNT_URL).respond(404)
    missing = await client.post(
        "/api/riot-accounts/verifications", json={"riot_id": "Maître Yi#EUW"}
    )
    assert missing.json()["error"]["code"] == "riot_id_not_found"

    riot_mock.get(ACCOUNT_URL).respond(403)
    riot_mock.get("https://euw1.api.riotgames.com/lol/status/v4/platform-data").respond(403)
    expired_key = await client.post(
        "/api/riot-accounts/verifications", json={"riot_id": "Maître Yi#EUW"}
    )
    assert expired_key.status_code == 503
    assert expired_key.json()["error"]["code"] == "riot_key_invalid"


async def test_unlink_only_own_account(login: Login, riot_mock: respx.Router) -> None:
    alice, mallory = await login("alice"), await login("mallory")
    summoner = mock_account(riot_mock)
    started = (
        await alice.post("/api/riot-accounts/verifications", json={"riot_id": "Maître Yi#EUW"})
    ).json()
    set_icon(summoner, started["expected_icon_id"])
    account = (await alice.post(f"/api/riot-accounts/verifications/{started['id']}/check")).json()
    assert (await mallory.delete(f"/api/riot-accounts/{account['id']}")).status_code == 404
    assert (await alice.delete(f"/api/riot-accounts/{account['id']}")).status_code == 204
    assert (await alice.get("/api/me")).json()["riot_accounts"] == []
