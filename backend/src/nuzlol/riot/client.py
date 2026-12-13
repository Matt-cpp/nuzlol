"""Client de l'API Riot (côté serveur uniquement : la clé ne quitte jamais le backend)."""

from __future__ import annotations

import asyncio
from typing import Any, Literal, cast
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field

from nuzlol.riot.ratelimit import NoopRateLimiter, Priority, RateLimiter


class RiotError(Exception):
    pass


class RiotAuthError(RiotError):
    """401/403 : clé absente, invalide ou expirée (une clé de dev expire après 24 h)."""


class RiotForbidden(RiotError):
    """403 sur une ressource précise alors que la clé fonctionne : Riot refuse de servir
    certains matchs (match-v5 et sa timeline). Réessayer ne sert à rien."""


class RiotUnavailable(RiotError):
    """Erreurs serveur ou 429 répétés malgré les nouvelles tentatives."""


class _Dto(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True, frozen=True)


class Account(_Dto):
    puuid: str
    game_name: str = Field(alias="gameName")
    tag_line: str = Field(alias="tagLine")


class Summoner(_Dto):
    puuid: str
    profile_icon_id: int = Field(alias="profileIconId")
    summoner_level: int = Field(alias="summonerLevel")


class SpectatorParticipant(_Dto):
    puuid: str | None = None
    champion_id: int = Field(alias="championId")
    team_id: int = Field(alias="teamId")


class ActiveGame(_Dto):
    game_id: int = Field(alias="gameId")
    platform_id: str = Field(alias="platformId")
    queue_id: int = Field(alias="gameQueueConfigId", default=0)
    game_start_time: int = Field(alias="gameStartTime", default=0)
    game_length: int = Field(alias="gameLength", default=0)
    participants: list[SpectatorParticipant] = Field(default_factory=list[SpectatorParticipant])

    @property
    def match_id(self) -> str:
        """Identifiant match-v5 correspondant, ex. `EUW1_7123456789`."""
        return f"{self.platform_id}_{self.game_id}"

    def champion_of(self, puuid: str) -> int | None:
        return next((p.champion_id for p in self.participants if p.puuid == puuid), None)


RouteKind = Literal["platform", "region"]


class RiotClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        api_key: str,
        *,
        platform: str = "euw1",
        region: str = "europe",
        limiter: RateLimiter | None = None,
        max_attempts: int = 4,
        backoff: float = 0.5,
    ) -> None:
        self._http = http
        self._api_key = api_key
        self.platform = platform
        self.region = region
        self._limiter: RateLimiter = limiter or NoopRateLimiter()
        self._max_attempts = max_attempts
        self._backoff = backoff

    # --- Endpoints ----------------------------------------------------------------------------

    async def account_by_riot_id(
        self, game_name: str, tag_line: str, priority: Priority = Priority.INTERACTIVE
    ) -> Account | None:
        path = (
            f"/riot/account/v1/accounts/by-riot-id/{quote(game_name, safe='')}"
            f"/{quote(tag_line, safe='')}"
        )
        data = await self._get("region", "account-v1.by-riot-id", path, priority=priority)
        return Account.model_validate(data) if data is not None else None

    async def account_by_puuid(
        self, puuid: str, priority: Priority = Priority.BACKGROUND
    ) -> Account | None:
        path = f"/riot/account/v1/accounts/by-puuid/{quote(puuid, safe='')}"
        data = await self._get("region", "account-v1.by-puuid", path, priority=priority)
        return Account.model_validate(data) if data is not None else None

    async def summoner_by_puuid(
        self, puuid: str, priority: Priority = Priority.INTERACTIVE
    ) -> Summoner | None:
        path = f"/lol/summoner/v4/summoners/by-puuid/{quote(puuid, safe='')}"
        data = await self._get("platform", "summoner-v4.by-puuid", path, priority=priority)
        return Summoner.model_validate(data) if data is not None else None

    async def active_game(
        self, puuid: str, priority: Priority = Priority.BACKGROUND
    ) -> ActiveGame | None:
        """Partie en cours, ou None (spectator renvoie 404 hors partie)."""
        path = f"/lol/spectator/v5/active-games/by-summoner/{quote(puuid, safe='')}"
        data = await self._get("platform", "spectator-v5.active-game", path, priority=priority)
        return ActiveGame.model_validate(data) if data is not None else None

    async def match_ids(
        self,
        puuid: str,
        *,
        start_time: int | None = None,
        count: int = 20,
        queue: int | None = None,
        priority: Priority = Priority.BACKGROUND,
    ) -> list[str]:
        params: dict[str, str | int] = {"count": count}
        if start_time is not None:
            params["startTime"] = start_time
        if queue is not None:
            params["queue"] = queue
        path = f"/lol/match/v5/matches/by-puuid/{quote(puuid, safe='')}/ids"
        data = await self._get("region", "match-v5.ids", path, params=params, priority=priority)
        return [str(m) for m in cast(list[object], data)] if isinstance(data, list) else []

    async def challenger_puuids(self, priority: Priority = Priority.BACKGROUND) -> list[str]:
        """PUUID des joueurs Challenger (Solo/Duo) : source de parties récentes pour les tests."""
        path = "/lol/league/v4/challengerleagues/by-queue/RANKED_SOLO_5x5"
        data = await self._get("platform", "league-v4.challenger", path, priority=priority)
        entries = (
            cast(list[dict[str, Any]], data.get("entries", [])) if isinstance(data, dict) else []
        )
        ranked = sorted(entries, key=lambda e: -int(e.get("leaguePoints", 0)))
        return [str(e["puuid"]) for e in ranked if e.get("puuid")]

    async def match(self, match_id: str, priority: Priority = Priority.INGEST) -> Any | None:
        path = f"/lol/match/v5/matches/{quote(match_id, safe='')}"
        return await self._get("region", "match-v5.match", path, priority=priority)

    async def timeline(self, match_id: str, priority: Priority = Priority.INGEST) -> Any | None:
        path = f"/lol/match/v5/matches/{quote(match_id, safe='')}/timeline"
        return await self._get("region", "match-v5.timeline", path, priority=priority)

    # --- Transport ----------------------------------------------------------------------------

    async def _get(
        self,
        kind: RouteKind,
        method: str,
        path: str,
        *,
        params: dict[str, str | int] | None = None,
        priority: Priority,
    ) -> Any | None:
        if not self._api_key:
            raise RiotAuthError("RIOT_API_KEY n'est pas configurée")
        route = self.platform if kind == "platform" else self.region
        url = f"https://{route}.api.riotgames.com{path}"
        timeout = 15.0 if priority is Priority.INTERACTIVE else None
        for attempt in range(self._max_attempts):
            await self._limiter.acquire(route, method, priority, timeout=timeout)
            try:
                response = await self._http.get(
                    url, params=params, headers={"X-Riot-Token": self._api_key}
                )
            except httpx.TransportError:
                await asyncio.sleep(self._backoff * 2**attempt)
                continue
            await self._limiter.update_limits(
                route,
                method,
                response.headers.get("X-App-Rate-Limit"),
                response.headers.get("X-Method-Rate-Limit"),
            )
            status = response.status_code
            if status == 200:
                return response.json()
            if status == 404:
                return None
            if status == 401:
                raise RiotAuthError(f"Clé Riot refusée ({status}, {method})")
            if status == 403:
                # Une clé invalide ou expirée renvoie aussi 403 : on ne conclut à la clé que
                # si un appel témoin est refusé lui aussi.
                if await self._key_works(priority, timeout):
                    raise RiotForbidden(f"Riot refuse cette ressource (403, {method}) : {path}")
                raise RiotAuthError(f"Clé Riot refusée ({status}, {method})")
            if status == 429:
                retry_after = _float(response.headers.get("Retry-After"), 1.0)
                limit_type = response.headers.get("X-Rate-Limit-Type", "")
                if limit_type == "application":
                    await self._limiter.block(route, None, retry_after)
                elif limit_type == "method":
                    await self._limiter.block(route, method, retry_after)
                else:  # "service" ou absent : surcharge côté Riot, on attend sans bloquer
                    await asyncio.sleep(max(retry_after, self._backoff * 2**attempt))
                continue
            if status >= 500:
                await asyncio.sleep(self._backoff * 2**attempt)
                continue
            raise RiotError(f"Réponse Riot inattendue : {status}")
        raise RiotUnavailable(f"API Riot indisponible ({method})")

    async def _key_works(self, priority: Priority, timeout: float | None) -> bool:
        """Appel témoin (état de la plateforme) : True si Riot accepte la clé, False s'il la
        refuse. Sans réponse nette (réseau, 429, 5xx), RiotUnavailable : on réessaiera."""
        method = "status-v4.platform-data"
        await self._limiter.acquire(self.platform, method, priority, timeout=timeout)
        try:
            response = await self._http.get(
                f"https://{self.platform}.api.riotgames.com/lol/status/v4/platform-data",
                headers={"X-Riot-Token": self._api_key},
            )
        except httpx.TransportError as exc:
            raise RiotUnavailable(f"API Riot indisponible ({method})") from exc
        await self._limiter.update_limits(
            self.platform,
            method,
            response.headers.get("X-App-Rate-Limit"),
            response.headers.get("X-Method-Rate-Limit"),
        )
        if response.status_code == 200:
            return True
        if response.status_code in (401, 403):
            return False
        raise RiotUnavailable(f"API Riot indisponible ({method} : {response.status_code})")


def _float(value: str | None, default: float) -> float:
    try:
        return float(value) if value is not None else default
    except ValueError:
        return default
