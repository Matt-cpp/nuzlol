"""Sessions côté serveur : le cookie porte un jeton aléatoire, la base n'en garde que le hash."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from nuzlol.auth.discord import DiscordUser
from nuzlol.db.base import utcnow
from nuzlol.db.models import Session, User

SESSION_LIFETIME = timedelta(days=30)
TOUCH_EVERY = timedelta(hours=1)


class SignupRefused(Exception):
    pass


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def create_session(session: AsyncSession, user_id: uuid.UUID) -> str:
    token = secrets.token_urlsafe(32)
    now = utcnow()
    session.add(
        Session(
            id_hash=hash_token(token),
            user_id=user_id,
            expires_at=now + SESSION_LIFETIME,
            last_seen_at=now,
        )
    )
    await session.flush()
    return token


async def resolve_session(session: AsyncSession, token: str) -> User | None:
    """Utilisateur de la session, ou None (inconnue, expirée). Prolonge les sessions actives."""
    row = await session.get(Session, hash_token(token))
    now = utcnow()
    if row is None or row.expires_at <= now:
        return None
    if row.last_seen_at is None or now - row.last_seen_at > TOUCH_EVERY:
        row.last_seen_at = now
        row.expires_at = now + SESSION_LIFETIME
    return await session.get(User, row.user_id)


async def revoke_session(session: AsyncSession, token: str) -> None:
    await session.execute(delete(Session).where(Session.id_hash == hash_token(token)))


async def upsert_discord_user(
    session: AsyncSession,
    profile: DiscordUser,
    *,
    allowed_ids: list[str],
    now: datetime | None = None,
) -> User:
    user = await session.scalar(select(User).where(User.discord_id == profile.id))
    if user is None:
        if allowed_ids and profile.id not in allowed_ids:
            raise SignupRefused("Ce compte Discord n'est pas autorisé sur ce site")
        user = User(discord_id=profile.id, display_name=profile.display_name)
        session.add(user)
    user.display_name = profile.display_name
    user.avatar_url = profile.avatar_url
    user.last_login_at = now or utcnow()
    await session.flush()
    return user
