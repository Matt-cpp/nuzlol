from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from nuzlol.db.base import Base
from nuzlol.db.models import User
from nuzlol.db.session import make_engine, make_sessionmaker
from nuzlol.domain.publisher import RecordingPublisher
from nuzlol.domain.runs import RunService
from tests.db_utils import database_url_for, migrate, recreate_database

MakeUser = Callable[..., Awaitable[uuid.UUID]]


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        uses_db = "engine" in getattr(item, "fixturenames", ())
        if uses_db or "test_migrations" in item.nodeid:
            item.add_marker(pytest.mark.db)


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    url = database_url_for()
    await recreate_database(url)
    engine = make_engine(url)
    await migrate(engine)
    yield engine
    await engine.dispose()


@pytest.fixture
async def sessions(engine: AsyncEngine) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield make_sessionmaker(engine)
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} CASCADE"))


@pytest.fixture
def publisher() -> RecordingPublisher:
    return RecordingPublisher()


@pytest.fixture
def service(
    sessions: async_sessionmaker[AsyncSession], publisher: RecordingPublisher
) -> RunService:
    return RunService(sessions, publisher)


@pytest.fixture
def make_user(sessions: async_sessionmaker[AsyncSession]) -> MakeUser:
    async def factory(name: str = "alice", unowned: list[int] | None = None) -> uuid.UUID:
        user_id = uuid.uuid4()
        async with sessions.begin() as session:
            session.add(
                User(
                    id=user_id,
                    discord_id=str(user_id.int)[:18],
                    display_name=name,
                    unowned_champions=unowned or [],
                )
            )
        return user_id

    return factory
