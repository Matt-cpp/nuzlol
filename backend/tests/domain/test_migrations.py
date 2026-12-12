from __future__ import annotations

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Connection

from nuzlol.db import models
from nuzlol.db.session import make_engine
from tests.db_utils import alembic_config, database_url_for, migrate, recreate_database


async def test_migrations_match_models_and_downgrade_cleanly() -> None:
    url = database_url_for("_migrations")
    await recreate_database(url)
    engine = make_engine(url)
    try:
        await migrate(engine)

        def diff(connection: Connection) -> list[object]:
            context = MigrationContext.configure(connection, opts={"compare_type": True})
            return list(compare_metadata(context, models.Base.metadata))

        async with engine.connect() as conn:
            assert await conn.run_sync(diff) == [], "Modèles et migrations divergent"

        def downgrade(connection: Connection) -> None:
            command.downgrade(alembic_config(connection), "base")

        async with engine.begin() as conn:
            await conn.run_sync(downgrade)
        await migrate(engine)
    finally:
        await engine.dispose()
