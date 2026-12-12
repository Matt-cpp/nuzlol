from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from nuzlol.api.deps import ContainerDep, DbSession
from nuzlol.api.schemas import ChampionView
from nuzlol.db.models import Champion
from nuzlol.engine import ruleset_json_schema

router = APIRouter(prefix="/api", tags=["divers"])


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/champions")
async def champions(session: DbSession) -> list[ChampionView]:
    rows = await session.scalars(select(Champion).order_by(Champion.name))
    return [ChampionView.model_validate(c) for c in rows]


@router.get("/rulesets/default")
async def default_ruleset(container: ContainerDep) -> dict[str, Any]:
    return container.default_ruleset.to_dict()


@router.get("/rulesets/schema")
async def ruleset_schema() -> dict[str, Any]:
    return ruleset_json_schema()
