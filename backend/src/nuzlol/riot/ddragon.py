"""Données statiques des champions (Data Dragon), rafraîchies à chaque nouveau patch."""

from __future__ import annotations

from typing import Any, cast

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.db.base import utcnow
from nuzlol.db.models import Champion

DDRAGON = "https://ddragon.leagueoflegends.com"


def icon_url(version: str, image: str) -> str:
    return f"{DDRAGON}/cdn/{version}/img/champion/{image}"


async def latest_version(http: httpx.AsyncClient) -> str:
    response = await http.get(f"{DDRAGON}/api/versions.json")
    response.raise_for_status()
    return str(cast(list[Any], response.json())[0])


async def sync_champions(
    http: httpx.AsyncClient, sessions: async_sessionmaker[AsyncSession], locale: str = "fr_FR"
) -> tuple[str, bool]:
    """Met la table `champions` à jour. Renvoie (version, True si elle a changé)."""
    version = await latest_version(http)
    async with sessions() as session:
        current = await session.scalar(select(Champion.ddragon_version).limit(1))
    if current == version:
        return version, False
    response = await http.get(f"{DDRAGON}/cdn/{version}/data/{locale}/champion.json")
    response.raise_for_status()
    data = cast(dict[str, dict[str, Any]], response.json()["data"])
    rows = [
        {
            "key": int(c["key"]),
            "slug": str(c["id"]),
            "name": str(c["name"]),
            "image": str(c["image"]["full"]),
            "ddragon_version": version,
            "updated_at": utcnow(),
        }
        for c in data.values()
    ]
    async with sessions.begin() as session:
        statement = insert(Champion).values(rows)
        await session.execute(
            statement.on_conflict_do_update(
                index_elements=[Champion.key],
                set_={
                    "slug": statement.excluded.slug,
                    "name": statement.excluded.name,
                    "image": statement.excluded.image,
                    "ddragon_version": statement.excluded.ddragon_version,
                    "updated_at": statement.excluded.updated_at,
                },
            )
        )
    return version, True
