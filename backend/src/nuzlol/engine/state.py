"""État d'une run, tel que le moteur le voit.

L'état est une projection : il se reconstruit entièrement en rejouant les événements.
Il est sérialisable (pydantic), ce qui permet d'en garder un instantané en cache.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class RunKind(StrEnum):
    SOLO = "solo"
    TEAM = "team"


class RunStatus(StrEnum):
    LOBBY = "lobby"
    ACTIVE = "active"
    FINISHED = "finished"


class GameType(StrEnum):
    CLASSIC = "classic"
    CAPTURE = "capture"


class ChampionStatus(StrEnum):
    ALIVE = "alive"
    DEAD = "dead"


class AcquisitionSource(StrEnum):
    STARTER = "starter"
    DROP = "drop"
    WHEEL = "wheel"


class DeathReason(StrEnum):
    LOSS = "loss"
    PENALTY = "penalty"


class RosterEntry(BaseModel):
    champion: int
    status: ChampionStatus = ChampionStatus.ALIVE
    source: AcquisitionSource
    acquired_match_id: str | None = None
    died_match_id: str | None = None
    death_reason: DeathReason | None = None


class PendingGame(BaseModel):
    """Partie détectée, pas encore résolue. Son type est figé."""

    match_id: str
    ordinal: int
    game_type: GameType
    champion: int
    live: bool


class MemberState(BaseModel):
    member_id: str
    roster: dict[int, RosterEntry] = Field(default_factory=dict[int, RosterEntry])
    starter_offer: list[int] | None = None
    unowned: set[int] = Field(default_factory=set[int])
    pending: dict[str, PendingGame] = Field(default_factory=dict[str, PendingGame])
    resolved: set[str] = Field(default_factory=set[str])
    eliminated: bool = False

    @property
    def has_started(self) -> bool:
        return bool(self.roster)

    @property
    def alive(self) -> list[int]:
        return sorted(c for c, e in self.roster.items() if e.status is ChampionStatus.ALIVE)

    @property
    def dead(self) -> list[int]:
        return sorted(c for c, e in self.roster.items() if e.status is ChampionStatus.DEAD)

    def is_alive(self, champion: int) -> bool:
        entry = self.roster.get(champion)
        return entry is not None and entry.status is ChampionStatus.ALIVE


class RunState(BaseModel):
    run_id: str
    kind: RunKind
    status: RunStatus = RunStatus.LOBBY
    members: dict[str, MemberState] = Field(default_factory=dict[str, MemberState])
    counters: dict[str, int] = Field(
        default_factory=dict[str, int],
        description="Parties valides comptées, par portée ('team' ou id du membre)",
    )
    champion_pool: list[int] = Field(default_factory=list[int])
    end_reason: str | None = None

    @classmethod
    def new(cls, run_id: str, kind: RunKind) -> RunState:
        return cls(run_id=run_id, kind=kind)
