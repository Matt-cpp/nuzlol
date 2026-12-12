"""Connexion Discord (OAuth2, scope `identify` : identifiant, pseudo, avatar)."""

from __future__ import annotations

from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ConfigDict

AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
TOKEN_URL = "https://discord.com/api/oauth2/token"
ME_URL = "https://discord.com/api/users/@me"


class DiscordError(Exception):
    pass


class DiscordUser(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    username: str
    global_name: str | None = None
    avatar: str | None = None

    @property
    def display_name(self) -> str:
        return self.global_name or self.username

    @property
    def avatar_url(self) -> str | None:
        if not self.avatar:
            return None
        return f"https://cdn.discordapp.com/avatars/{self.id}/{self.avatar}.png"


class DiscordClient:
    def __init__(self, http: httpx.AsyncClient, client_id: str, client_secret: str) -> None:
        self._http = http
        self._client_id = client_id
        self._client_secret = client_secret

    @property
    def configured(self) -> bool:
        return bool(self._client_id and self._client_secret)

    def authorize_url(self, *, state: str, redirect_uri: str) -> str:
        query = urlencode(
            {
                "client_id": self._client_id,
                "response_type": "code",
                "scope": "identify",
                "redirect_uri": redirect_uri,
                "state": state,
                "prompt": "none",
            }
        )
        return f"{AUTHORIZE_URL}?{query}"

    async def fetch_user(self, *, code: str, redirect_uri: str) -> DiscordUser:
        token = await self._http.post(
            TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
            },
            auth=(self._client_id, self._client_secret),
        )
        if token.status_code != 200:
            raise DiscordError(f"Échange du code refusé ({token.status_code})")
        access_token = token.json().get("access_token")
        if not isinstance(access_token, str):
            raise DiscordError("Réponse Discord sans access_token")
        me = await self._http.get(ME_URL, headers={"Authorization": f"Bearer {access_token}"})
        if me.status_code != 200:
            raise DiscordError(f"Profil Discord indisponible ({me.status_code})")
        return DiscordUser.model_validate(me.json())
