"""Lecture d'un match-v5 et de sa timeline du point de vue d'un joueur."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast

from nuzlol.engine.events import GameFinished

Json = dict[str, Any]


class MatchParseError(ValueError):
    pass


@dataclass(frozen=True)
class PlayerGame:
    match_id: str
    queue_id: int
    champion: int
    win: bool
    remake: bool
    started_at: datetime
    ended_at: datetime
    duration_s: int
    kills: dict[int, int] = field(default_factory=dict[int, int])

    def to_event(self, member_id: str) -> GameFinished:
        return GameFinished(
            member_id=member_id,
            match_id=self.match_id,
            champion=self.champion,
            queue_id=self.queue_id,
            win=self.win,
            remake=self.remake,
            kills=dict(self.kills),
        )


def _participants(data: Json) -> list[Json]:
    return cast(list[Json], data.get("info", {}).get("participants", []))


def _ms(value: object) -> datetime:
    return datetime.fromtimestamp(int(cast(int, value)) / 1000, tz=UTC)


def parse_player_game(match: Json, timeline: Json, puuid: str) -> PlayerGame:
    """Résultat, champion joué et champions ennemis tués par le joueur.

    Les kills viennent des événements `CHAMPION_KILL` de la timeline dont `killerId` est le
    participant du joueur ; `victimId` désigne le participant tué, donc son champion.
    """
    info: Json = match.get("info", {})
    match_id = str(match.get("metadata", {}).get("matchId", ""))
    participants = _participants(match)
    me = next((p for p in participants if p.get("puuid") == puuid), None)
    if me is None:
        raise MatchParseError(f"Le joueur ne figure pas dans {match_id}")

    # Correspondance participantId → participant (timeline : info.participants[].puuid).
    timeline_ids = {
        str(p.get("puuid")): int(p["participantId"])
        for p in _participants(timeline)
        if "participantId" in p
    }
    my_id = timeline_ids.get(puuid, int(me.get("participantId", 0)))
    by_id = {int(p["participantId"]): p for p in participants if "participantId" in p}
    if my_id not in by_id:
        raise MatchParseError(f"Participant introuvable dans la timeline de {match_id}")

    kills: Counter[int] = Counter()
    frames = cast(list[Json], timeline.get("info", {}).get("frames", []))
    for frame in frames:
        for event in cast(list[Json], frame.get("events", [])):
            if event.get("type") != "CHAMPION_KILL" or event.get("killerId") != my_id:
                continue
            victim = by_id.get(int(event.get("victimId", 0)))
            if victim is None or victim.get("teamId") == me.get("teamId"):
                continue
            kills[int(victim["championId"])] += 1

    started_at = _ms(info.get("gameStartTimestamp") or info.get("gameCreation", 0))
    duration = int(info.get("gameDuration", 0))
    ended_raw = info.get("gameEndTimestamp")
    ended_at = _ms(ended_raw) if ended_raw else started_at
    return PlayerGame(
        match_id=match_id,
        queue_id=int(info.get("queueId", 0)),
        champion=int(me["championId"]),
        win=bool(me.get("win")),
        remake=bool(me.get("gameEndedInEarlySurrender")),
        started_at=started_at,
        ended_at=ended_at,
        duration_s=duration,
        kills=dict(sorted(kills.items())),
    )


def trim_timeline(timeline: Json) -> Json:
    """Retire les statistiques minute par minute (volumineuses, inutiles ici)."""
    for frame in cast(list[Json], timeline.get("info", {}).get("frames", [])):
        frame.pop("participantFrames", None)
    return timeline
