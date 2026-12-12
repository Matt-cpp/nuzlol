"""Protection CSRF et cookies.

Les requêtes qui modifient des données (`POST`, `PUT`, `PATCH`, `DELETE` sous `/api/`) doivent
venir du site lui-même : l'en-tête `Origin` doit valoir l'origine de `PUBLIC_URL`. Les
navigateurs envoient toujours cet en-tête sur ces requêtes, et un site tiers ne peut pas le
falsifier. Le cookie de session est en plus `SameSite=Lax` et `HttpOnly`.
"""

from __future__ import annotations

import json
from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send

from nuzlol.auth.sessions import SESSION_LIFETIME

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class OriginCheckMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] not in SAFE_METHODS
            and str(scope["path"]).startswith("/api/")
        ):
            allowed: str = scope["app"].state.container.settings.public_origin
            headers: dict[bytes, bytes] = dict(scope["headers"])
            origin = headers.get(b"origin", b"").decode("latin-1")
            if origin != allowed:
                await _forbidden(send)
                return
        await self.app(scope, receive, send)


async def _forbidden(send: Send) -> None:
    body = json.dumps(
        {"error": {"code": "bad_origin", "message": "Requête refusée (origine inconnue)"}}
    ).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 403,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", b"%d" % len(body)),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


def session_cookie_options(secure: bool) -> dict[str, Any]:
    return {
        "httponly": True,
        "secure": secure,
        "samesite": "lax",
        "path": "/",
        "max_age": int(SESSION_LIFETIME.total_seconds()),
    }
