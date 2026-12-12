"""Récupère de vraies parties (match-v5 + timeline) et les anonymise pour les tests.

    python scripts/fetch_fixtures.py                    # joueurs Challenger EUW
    python scripts/fetch_fixtures.py --riot-id "Nom#TAG"

Cherche une victoire et une défaite en Solo/Duo, un remake et une partie d'une file non
comptée. Les identifiants (PUUID, Riot ID, summonerId) sont remplacés de façon cohérente
entre le match et sa timeline ; les `participantFrames` de la timeline (statistiques minute
par minute, inutiles ici et volumineuses) sont retirées. Respecte les quotas via Redis.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any, cast

import httpx
from redis.asyncio import Redis

from nuzlol.domain.accounts import parse_riot_id
from nuzlol.riot.client import RiotClient
from nuzlol.riot.parsing import trim_timeline
from nuzlol.riot.ratelimit import Priority, RedisRateLimiter
from nuzlol.settings import get_settings

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "riot" / "fixtures"
RANKED_SOLO = 420
COUNTED = {400, 420, 440}
NAME_KEYS = {"riotIdGameName", "summonerName", "riotIdName"}
MAX_MATCHES = 160


class Anonymizer:
    def __init__(self) -> None:
        self.puuids: dict[str, str] = {}
        self.summoner_ids: dict[str, str] = {}

    def puuid(self, value: str) -> str:
        return self.puuids.setdefault(value, f"puuid-{len(self.puuids) + 1:02d}")

    def walk(self, node: Any) -> Any:
        if isinstance(node, list):
            return [self.walk(v) for v in cast(list[Any], node)]
        if not isinstance(node, dict):
            return node
        out: dict[str, Any] = {}
        for key, value in cast(dict[str, Any], node).items():
            if key == "puuid" and isinstance(value, str) and value not in ("", "BOT"):
                out[key] = self.puuid(value)
            elif (
                key == "participants"
                and isinstance(value, list)
                and value
                and all(isinstance(v, str) for v in cast(list[Any], value))
            ):
                out[key] = [self.puuid(str(v)) for v in cast(list[Any], value)]
            elif key in NAME_KEYS and isinstance(value, str):
                out[key] = ""
            elif key == "riotIdTagline" and isinstance(value, str):
                out[key] = "EUW"
            elif key == "summonerId" and isinstance(value, str):
                out[key] = self.summoner_ids.setdefault(value, f"summ-{len(self.summoner_ids) + 1}")
            else:
                out[key] = self.walk(value)
        return out

    def finalize_names(self, data: Any) -> None:
        """Pseudos lisibles et stables : Joueur01…Joueur10 selon le PUUID anonymisé."""
        for participant in data.get("info", {}).get("participants", []):
            if "riotIdGameName" in participant:
                participant["riotIdGameName"] = "Joueur" + participant["puuid"].split("-")[1]
                participant["summonerName"] = ""


def classify(match: dict[str, Any], puuid: str) -> str | None:
    info = match["info"]
    me = next((p for p in info["participants"] if p["puuid"] == puuid), None)
    if me is None:
        return None
    if me.get("gameEndedInEarlySurrender"):
        return "remake"
    if info["queueId"] not in COUNTED:
        return "uncounted_queue"
    if info["queueId"] == RANKED_SOLO:
        return "ranked_win" if me["win"] else "ranked_loss"
    return None


async def main(riot_id: str | None) -> None:
    settings = get_settings()
    redis = Redis.from_url(settings.redis_url)
    async with httpx.AsyncClient(timeout=20) as http:
        riot = RiotClient(
            http,
            settings.riot_api_key.get_secret_value(),
            platform=settings.riot_platform,
            region=settings.riot_region,
            limiter=RedisRateLimiter(redis),
        )
        if riot_id:
            name, tag = parse_riot_id(riot_id)
            account = await riot.account_by_riot_id(name, tag)
            assert account, "Riot ID introuvable"
            players = [account.puuid]
        else:
            players = (await riot.challenger_puuids())[:60]
        index_path = FIXTURES / "index.json"
        index: dict[str, Any] = (
            json.loads(index_path.read_text("utf-8")) if index_path.exists() else {}
        )
        wanted = {"ranked_win", "ranked_loss", "remake", "uncounted_queue"} - index.keys()
        found: dict[str, tuple[str, dict[str, Any]]] = {}
        fetched = 0
        if "uncounted_queue" in wanted:  # file non comptée : on filtre directement par file
            for puuid in players[:40]:
                ids = [
                    m
                    for q in (450, 480, 490)
                    for m in await riot.match_ids(puuid, count=1, queue=q)
                ]
                match = await riot.match(ids[0]) if ids else None
                fetched += bool(ids)
                if match and classify(match, puuid) == "uncounted_queue":
                    found["uncounted_queue"] = (puuid, match)
                    print(f"  uncounted_queue: {ids[0]}")
                    break
        for puuid in players:
            if not wanted - found.keys() or fetched >= MAX_MATCHES:
                break
            for match_id in await riot.match_ids(puuid, count=4):
                if not wanted - found.keys() or fetched >= MAX_MATCHES:
                    break
                match = await riot.match(match_id, priority=Priority.BACKGROUND)
                fetched += 1
                kind = classify(match, puuid) if match else None
                if match and kind in wanted and kind not in found:
                    found[kind] = (puuid, match)
                    print(f"  {kind}: {match_id}")
        print(f"{fetched} matchs examinés ; trouvés : {sorted(found)}")

        for kind, (puuid, match) in sorted(found.items()):
            timeline = await riot.timeline(match["metadata"]["matchId"])
            assert timeline is not None
            anon = Anonymizer()
            player = anon.puuid(puuid)
            clean_match = anon.walk(match)
            clean_timeline = trim_timeline(anon.walk(timeline))
            anon.finalize_names(clean_match)
            for suffix, data in (("match", clean_match), ("timeline", clean_timeline)):
                path = FIXTURES / f"{kind}.{suffix}.json"
                path.write_text(
                    json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8"
                )
            index[kind] = {"match_id": clean_match["metadata"]["matchId"], "player": player}
        index_path.write_text(json.dumps(index, indent=2, sort_keys=True) + "\n", "utf-8")
    await redis.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--riot-id", help="Riot ID dont prendre les parties (défaut : Challenger)")
    asyncio.run(main(parser.parse_args().riot_id))
