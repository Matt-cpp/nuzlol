"""Bases de test PostgreSQL, migrées par Alembic (ce qui teste aussi les migrations)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

BACKEND = Path(__file__).resolve().parents[1]
DEFAULT_URL = "postgresql+asyncpg://nuzlol:nuzlol@localhost:5432/nuzlol_test"


def database_url_for(suffix: str = "") -> str:
    url = make_url(os.environ.get("TEST_DATABASE_URL", DEFAULT_URL))
    return url.set(database=f"{url.database}{suffix}").render_as_string(hide_password=False)


async def recreate_database(url: str) -> None:
    """Supprime et recrée la base. Sans PostgreSQL : skip (ou échec si REQUIRE_DB=1)."""
    target = make_url(url)
    admin = create_async_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        async with admin.connect() as conn:
            name = target.database
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
    except (OSError, ConnectionError) as exc:
        if os.environ.get("REQUIRE_DB") == "1":
            raise
        pytest.skip(f"PostgreSQL indisponible ({exc})")
    finally:
        await admin.dispose()


def alembic_config(connection: Connection) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.attributes["connection"] = connection
    return config


async def migrate(engine: AsyncEngine, revision: str = "head") -> None:
    def run(connection: Connection) -> None:
        command.upgrade(alembic_config(connection), revision)

    async with engine.begin() as conn:
        await conn.run_sync(run)
