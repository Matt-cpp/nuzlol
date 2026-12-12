from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable

import httpx
import pytest
import respx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.api.app import create_app
from nuzlol.api.container import Container
from nuzlol.api.deps import SESSION_COOKIE
from nuzlol.auth.discord import DiscordClient
from nuzlol.auth.sessions import create_session
from nuzlol.domain.runs import RunService
from nuzlol.riot.client import RiotClient
from nuzlol.settings import Settings
from tests.conftest import MakeUser

ORIGIN = "http://testserver"


class UserClient(httpx.AsyncClient):
    """Client HTTP connecté ; `user_id` est l'utilisateur correspondant."""

    user_id: uuid.UUID


Login = Callable[..., Awaitable[UserClient]]


@pytest.fixture
def riot_mock() -> respx.Router:
    """Simule les hôtes Riot ; toute requête non prévue échoue."""
    return respx.Router(assert_all_called=False)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        public_url=ORIGIN,
        riot_api_key="RGAPI-test",  # pyright: ignore[reportArgumentType]
        discord_client_id="discord-id",
        discord_client_secret="discord-secret",  # pyright: ignore[reportArgumentType]
        dev_login=True,
    )


@pytest.fixture
async def container(
    sessions: async_sessionmaker[AsyncSession], settings: Settings, riot_mock: respx.Router
) -> AsyncIterator[Container]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(riot_mock.handler))
    yield Container(
        settings=settings,
        sessions=sessions,
        runs=RunService(sessions),
        riot=RiotClient(http, "RGAPI-test", backoff=0),
        discord=DiscordClient(http, "discord-id", "discord-secret"),
    )
    await http.aclose()


@pytest.fixture
async def anonymous(container: Container) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(container)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN}
    ) as client:
        yield client


@pytest.fixture
async def login(
    container: Container, sessions: async_sessionmaker[AsyncSession], make_user: MakeUser
) -> AsyncIterator[Login]:
    """`await login("alice")` : client HTTP connecté sous un nouvel utilisateur."""
    app = create_app(container)
    clients: list[UserClient] = []

    async def factory(name: str = "alice", unowned: list[int] | None = None) -> UserClient:
        user_id = await make_user(name, unowned)
        async with sessions.begin() as session:
            token = await create_session(session, user_id)
        client = UserClient(
            transport=httpx.ASGITransport(app=app),
            base_url=ORIGIN,
            headers={"Origin": ORIGIN},
            cookies={SESSION_COOKIE: token},
        )
        client.user_id = user_id
        clients.append(client)
        return client

    yield factory
    for client in clients:
        await client.aclose()


def user_id(client: UserClient) -> uuid.UUID:
    return client.user_id
