"""Dépendances FastAPI : session de base, utilisateur courant, contrôle d'accès aux runs.

Toute route sous `/api/runs/{run_id}` dépend de `require_member` (ou `require_owner`, qui
l'inclut) : un test vérifie automatiquement qu'aucune n'y échappe. Un non-membre reçoit 404,
ce qui ne révèle même pas l'existence de la run.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from nuzlol.api.container import Container
from nuzlol.api.errors import ApiError
from nuzlol.auth.sessions import resolve_session
from nuzlol.db.models import MemberRole, Run, RunMember, User

SESSION_COOKIE = "nuzlol_session"


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


ContainerDep = Annotated[Container, Depends(get_container)]


async def db_session(container: ContainerDep) -> AsyncIterator[AsyncSession]:
    """Session par requête. Les routes qui écrivent appellent `commit()` explicitement."""
    async with container.sessions() as session:
        yield session


# Portée « function » : la session est rendue dès la fin de la route, avant l'envoi de la
# réponse (un flux SSE de plusieurs heures ne garde donc pas de connexion PostgreSQL).
DbSession = Annotated[AsyncSession, Depends(db_session, scope="function")]


async def optional_user(request: Request, session: DbSession) -> User | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    user = await resolve_session(session, token)
    await session.commit()  # prolongation éventuelle de la session
    return user


async def current_user(user: Annotated[User | None, Depends(optional_user)]) -> User:
    if user is None:
        raise ApiError(401, "unauthenticated", "Connexion requise")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


@dataclass(frozen=True)
class Membership:
    run: Run
    member: RunMember
    user: User

    @property
    def is_owner(self) -> bool:
        return self.member.role is MemberRole.OWNER


async def require_member(run_id: uuid.UUID, user: CurrentUser, session: DbSession) -> Membership:
    member = await session.get(RunMember, (run_id, user.id))
    run = await session.get(Run, run_id) if member is not None else None
    if member is None or run is None:
        raise ApiError(404, "run_not_found", "Run introuvable")
    return Membership(run=run, member=member, user=user)


async def require_owner(membership: Annotated[Membership, Depends(require_member)]) -> Membership:
    if not membership.is_owner:
        raise ApiError(403, "owner_only", "Réservé à l'owner de la run")
    return membership


MemberDep = Annotated[Membership, Depends(require_member)]
OwnerDep = Annotated[Membership, Depends(require_owner)]
