"""Erreurs de l'API : toujours `{"error": {"code": ..., "message": ...}}`."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from nuzlol.auth.discord import DiscordError
from nuzlol.auth.sessions import SignupRefused
from nuzlol.domain.accounts import AccountError
from nuzlol.domain.invites import InviteError
from nuzlol.domain.runs import NotFound
from nuzlol.engine import AlreadyProcessed, RuleViolation
from nuzlol.riot.client import RiotAuthError, RiotError
from nuzlol.riot.ratelimit import RiotRateLimited


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


INVITE_STATUS = {"invite_not_found": 404, "invite_expired": 410, "invite_used_up": 410}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(request: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status, exc.code, exc.message)

    @app.exception_handler(AlreadyProcessed)
    async def _already(request: Request, exc: AlreadyProcessed) -> JSONResponse:
        return error_response(409, exc.code, exc.message)

    @app.exception_handler(RuleViolation)
    async def _rule(request: Request, exc: RuleViolation) -> JSONResponse:
        return error_response(409, exc.code, exc.message)

    @app.exception_handler(NotFound)
    async def _not_found(request: Request, exc: NotFound) -> JSONResponse:
        return error_response(404, "not_found", str(exc))

    @app.exception_handler(AccountError)
    async def _account(request: Request, exc: AccountError) -> JSONResponse:
        status = 404 if exc.code == "verification_not_found" else 400
        return error_response(status, exc.code, exc.message)

    @app.exception_handler(InviteError)
    async def _invite(request: Request, exc: InviteError) -> JSONResponse:
        return error_response(INVITE_STATUS.get(exc.code, 409), exc.code, exc.message)

    @app.exception_handler(SignupRefused)
    async def _signup(request: Request, exc: SignupRefused) -> JSONResponse:
        return error_response(403, "signup_refused", str(exc))

    @app.exception_handler(RiotAuthError)
    async def _riot_key(request: Request, exc: RiotAuthError) -> JSONResponse:
        return error_response(503, "riot_key_invalid", "Clé API Riot invalide ou expirée")

    @app.exception_handler(RiotRateLimited)
    async def _riot_quota(request: Request, exc: RiotRateLimited) -> JSONResponse:
        return error_response(503, "riot_rate_limited", "Quota Riot atteint, réessaie plus tard")

    @app.exception_handler(RiotError)
    async def _riot(request: Request, exc: RiotError) -> JSONResponse:
        return error_response(503, "riot_unavailable", "API Riot indisponible")

    @app.exception_handler(DiscordError)
    async def _discord(request: Request, exc: DiscordError) -> JSONResponse:
        return error_response(502, "discord_error", "Connexion Discord impossible")
