from __future__ import annotations

import secrets

from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from nuzlol.api.deps import SESSION_COOKIE, ContainerDep, DbSession
from nuzlol.api.errors import ApiError
from nuzlol.api.schemas import AuthConfig, DevLoginIn, UserView
from nuzlol.api.security import session_cookie_options
from nuzlol.auth.discord import DiscordUser
from nuzlol.auth.sessions import create_session, revoke_session, upsert_discord_user
from nuzlol.db.models import User

router = APIRouter(prefix="/api/auth", tags=["auth"])

STATE_COOKIE = "nuzlol_oauth_state"


def _redirect_uri(public_url: str) -> str:
    return f"{public_url.rstrip('/')}/api/auth/discord/callback"


@router.get("/config")
async def auth_config(container: ContainerDep) -> AuthConfig:
    """Moyens de connexion disponibles (pour la page d'accueil)."""
    return AuthConfig(discord=container.discord.configured, dev_login=container.settings.dev_login)


@router.get("/discord/login")
async def discord_login(container: ContainerDep) -> RedirectResponse:
    if not container.discord.configured:
        raise ApiError(503, "discord_not_configured", "Connexion Discord non configurée")
    state = secrets.token_urlsafe(24)
    url = container.discord.authorize_url(
        state=state, redirect_uri=_redirect_uri(container.settings.public_url)
    )
    response = RedirectResponse(url, status_code=302)
    response.set_cookie(
        STATE_COOKIE,
        state,
        max_age=600,
        httponly=True,
        secure=container.settings.secure_cookies,
        samesite="lax",
        path="/api/auth",
    )
    return response


@router.get("/discord/callback")
async def discord_callback(
    request: Request,
    container: ContainerDep,
    session: DbSession,
    code: str | None = None,
    state: str | None = None,
) -> RedirectResponse:
    settings = container.settings
    expected = request.cookies.get(STATE_COOKIE)
    if not code or not state or not expected or not secrets.compare_digest(state, expected):
        return RedirectResponse(f"{settings.public_url}/?login=failed", status_code=302)
    profile = await container.discord.fetch_user(
        code=code, redirect_uri=_redirect_uri(settings.public_url)
    )
    user = await upsert_discord_user(session, profile, allowed_ids=settings.allowed_discord_ids)
    token = await create_session(session, user.id)
    await session.commit()
    response = RedirectResponse(f"{settings.public_url}/", status_code=302)
    response.set_cookie(SESSION_COOKIE, token, **session_cookie_options(settings.secure_cookies))
    response.delete_cookie(STATE_COOKIE, path="/api/auth")
    return response


@router.post("/dev-login")
async def dev_login(
    body: DevLoginIn, container: ContainerDep, session: DbSession, response: Response
) -> UserView:
    """Connexion sans Discord, activée seulement avec DEV_LOGIN=true (développement local)."""
    if not container.settings.dev_login:
        raise ApiError(404, "not_found", "Not Found")
    discord_id = f"dev:{body.display_name.lower()}"
    user = await session.scalar(select(User).where(User.discord_id == discord_id))
    if user is None:
        user = await upsert_discord_user(
            session, DiscordUser(id=discord_id, username=body.display_name), allowed_ids=[]
        )
    token = await create_session(session, user.id)
    await session.commit()
    response.set_cookie(
        SESSION_COOKIE, token, **session_cookie_options(container.settings.secure_cookies)
    )
    return UserView.model_validate(user)


@router.post("/logout", status_code=204)
async def logout(request: Request, session: DbSession, response: Response) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await revoke_session(session, token)
        await session.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
