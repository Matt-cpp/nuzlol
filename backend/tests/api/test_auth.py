from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import httpx
import respx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.api.container import Container
from nuzlol.api.deps import SESSION_COOKIE
from nuzlol.auth.discord import ME_URL, TOKEN_URL
from nuzlol.db.models import User
from tests.api.conftest import ORIGIN, Login


def mock_discord(riot_mock: respx.Router, discord_id: str = "123456789") -> None:
    riot_mock.post(TOKEN_URL).respond(200, json={"access_token": "tok", "token_type": "Bearer"})
    riot_mock.get(ME_URL).respond(
        200, json={"id": discord_id, "username": "alice", "global_name": "Alice", "avatar": "ab"}
    )


async def start_login(client: httpx.AsyncClient) -> str:
    response = await client.get("/api/auth/discord/login")
    assert response.status_code == 302
    location = urlsplit(response.headers["location"])
    assert location.netloc == "discord.com"
    query = parse_qs(location.query)
    assert query["redirect_uri"] == [f"{ORIGIN}/api/auth/discord/callback"]
    assert query["scope"] == ["identify"]
    return query["state"][0]


async def test_discord_login_creates_user_and_session(
    anonymous: httpx.AsyncClient,
    riot_mock: respx.Router,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    mock_discord(riot_mock)
    state = await start_login(anonymous)
    response = await anonymous.get(f"/api/auth/discord/callback?code=abc&state={state}")
    assert response.status_code == 302
    assert response.headers["location"] == f"{ORIGIN}/"
    cookie = response.cookies.get(SESSION_COOKIE)
    assert cookie
    set_cookie = response.headers.get_list("set-cookie")
    assert any("HttpOnly" in c and "SameSite=lax" in c for c in set_cookie if SESSION_COOKIE in c)

    me = await anonymous.get("/api/me")  # le client a gardé le cookie
    assert me.status_code == 200
    assert me.json()["user"]["display_name"] == "Alice"
    async with sessions() as s:
        user = await s.scalar(select(User).where(User.discord_id == "123456789"))
        assert user and user.avatar_url and user.avatar_url.endswith("/123456789/ab.png")


async def test_callback_with_wrong_state_is_refused(
    anonymous: httpx.AsyncClient, riot_mock: respx.Router
) -> None:
    mock_discord(riot_mock)
    await start_login(anonymous)
    response = await anonymous.get("/api/auth/discord/callback?code=abc&state=forged")
    assert response.status_code == 302
    assert response.headers["location"].endswith("?login=failed")
    assert SESSION_COOKIE not in response.cookies


async def test_signup_restricted_to_allowed_ids(
    anonymous: httpx.AsyncClient, riot_mock: respx.Router, container: Container
) -> None:
    container.settings.allowed_discord_ids = ["999"]
    mock_discord(riot_mock, discord_id="123")
    state = await start_login(anonymous)
    response = await anonymous.get(f"/api/auth/discord/callback?code=abc&state={state}")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "signup_refused"


async def test_discord_failure_is_reported(
    anonymous: httpx.AsyncClient, riot_mock: respx.Router
) -> None:
    riot_mock.post(TOKEN_URL).respond(400, json={"error": "invalid_grant"})
    state = await start_login(anonymous)
    response = await anonymous.get(f"/api/auth/discord/callback?code=bad&state={state}")
    assert response.status_code == 502


async def test_dev_login_only_when_enabled(
    anonymous: httpx.AsyncClient, container: Container
) -> None:
    response = await anonymous.post("/api/auth/dev-login", json={"display_name": "Bob"})
    assert response.status_code == 200
    assert (await anonymous.get("/api/me")).json()["user"]["display_name"] == "Bob"
    container.settings.dev_login = False
    assert (
        await anonymous.post("/api/auth/dev-login", json={"display_name": "Bob"})
    ).status_code == 404


async def test_logout_revokes_the_session(login: Login) -> None:
    client = await login("alice")
    assert (await client.get("/api/me")).status_code == 200
    token = client.cookies.get(SESSION_COOKIE)
    assert (await client.post("/api/auth/logout")).status_code == 204
    client.cookies.set(SESSION_COOKIE, token or "x")  # rejouer l'ancien jeton
    response = await client.get("/api/me")
    assert response.status_code == 401


async def test_anonymous_and_bogus_cookie(anonymous: httpx.AsyncClient) -> None:
    assert (await anonymous.get("/api/me")).status_code == 401
    anonymous.cookies.set(SESSION_COOKIE, "n'importe quoi")
    response = await anonymous.get("/api/me")
    assert response.status_code == 401
