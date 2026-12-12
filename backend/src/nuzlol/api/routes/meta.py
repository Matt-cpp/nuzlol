from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from nuzlol.api.deps import DbSession
from nuzlol.api.schemas import ChampionView
from nuzlol.db.models import Champion

router = APIRouter(prefix="/api", tags=["divers"])


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/champions")
async def champions(session: DbSession) -> list[ChampionView]:
    rows = await session.scalars(select(Champion).order_by(Champion.name))
    return [ChampionView.model_validate(c) for c in rows]
