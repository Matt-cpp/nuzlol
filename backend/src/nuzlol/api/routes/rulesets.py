"""Rulesets enregistrés : chaque joueur gère les siens (privés), à partir du ruleset par défaut.

Créer une run copie et fige le ruleset choisi : le modifier ensuite ne change aucune run.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import ValidationError
from sqlalchemy import select

from nuzlol.api.deps import ContainerDep, CurrentUser, DbSession
from nuzlol.api.errors import ApiError
from nuzlol.api.schemas import RulesetIn, RulesetView
from nuzlol.db.models import RulesetRecord, User
from nuzlol.engine import Ruleset, ruleset_json_schema
from nuzlol.engine.ruleset import SCHEMA_VERSION

router = APIRouter(prefix="/api/rulesets", tags=["rulesets"])


def validated(body: RulesetIn) -> dict[str, Any]:
    try:
        return Ruleset.from_dict({**body.config, "name": body.name}).to_dict()
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])} : {e['msg']}" for e in exc.errors()
        )
        raise ApiError(422, "invalid_ruleset", f"Ruleset invalide — {details}") from exc


async def owned(session: DbSession, ruleset_id: uuid.UUID, user: User) -> RulesetRecord:
    record = await session.get(RulesetRecord, ruleset_id)
    if record is None or record.owner_id != user.id:
        raise ApiError(404, "ruleset_not_found", "Ruleset introuvable")
    return record


@router.get("/default")
async def default_ruleset(container: ContainerDep) -> dict[str, Any]:
    return container.default_ruleset.to_dict()


@router.get("/schema")
async def schema() -> dict[str, Any]:
    """JSON Schema du ruleset : l'éditeur du front en génère son formulaire."""
    return ruleset_json_schema()


@router.get("")
async def list_rulesets(user: CurrentUser, session: DbSession) -> list[RulesetView]:
    rows = await session.scalars(
        select(RulesetRecord)
        .where(RulesetRecord.owner_id == user.id)
        .order_by(RulesetRecord.updated_at.desc())
    )
    return [RulesetView.model_validate(r) for r in rows]


@router.post("", status_code=201)
async def create_ruleset(body: RulesetIn, user: CurrentUser, session: DbSession) -> RulesetView:
    if body.parent_id is not None:
        await owned(session, body.parent_id, user)
    record = RulesetRecord(
        owner_id=user.id,
        parent_id=body.parent_id,
        name=body.name,
        schema_version=SCHEMA_VERSION,
        config=validated(body),
    )
    session.add(record)
    await session.commit()
    return RulesetView.model_validate(record)


@router.get("/{ruleset_id}")
async def get_ruleset(ruleset_id: uuid.UUID, user: CurrentUser, session: DbSession) -> RulesetView:
    return RulesetView.model_validate(await owned(session, ruleset_id, user))


@router.put("/{ruleset_id}")
async def update_ruleset(
    ruleset_id: uuid.UUID, body: RulesetIn, user: CurrentUser, session: DbSession
) -> RulesetView:
    record = await owned(session, ruleset_id, user)
    record.name = body.name
    record.config = validated(body)
    await session.commit()
    return RulesetView.model_validate(record)


@router.delete("/{ruleset_id}", status_code=204)
async def delete_ruleset(ruleset_id: uuid.UUID, user: CurrentUser, session: DbSession) -> None:
    await session.delete(await owned(session, ruleset_id, user))
    await session.commit()
