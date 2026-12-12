"""Effets produits par le moteur.

Chaque effet sait se réappliquer sur l'état (`apply`). Les règles ne modifient jamais
l'état directement : elles émettent des effets. On a ainsi une trace complète et ordonnée
de tout ce qui s'est passé (affichage, historique, notifications temps réel).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from nuzlol.engine.state import (
    AcquisitionSource,
    ChampionStatus,
    DeathReason,
    GameType,
    MemberState,
    PendingGame,
    RosterEntry,
    RunState,
    RunStatus,
)


class EffectBase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    def apply(self, state: RunState) -> None:
        """Par défaut, un effet est purement informatif."""


def _member(state: RunState, member_id: str) -> MemberState:
    return state.members[member_id]


# --- Cycle de vie -------------------------------------------------------------------------


class MemberAdded(EffectBase):
    type: Literal["member_added"] = "member_added"
    member_id: str
    unowned: list[int] = Field(default_factory=list[int])

    def apply(self, state: RunState) -> None:
        state.members[self.member_id] = MemberState(
            member_id=self.member_id, unowned=set(self.unowned)
        )


class RunActivated(EffectBase):
    type: Literal["run_activated"] = "run_activated"
    champion_pool: list[int]

    def apply(self, state: RunState) -> None:
        state.status = RunStatus.ACTIVE
        state.champion_pool = sorted(set(self.champion_pool))


class UnownedListSet(EffectBase):
    type: Literal["unowned_list_set"] = "unowned_list_set"
    member_id: str
    champions: list[int]

    def apply(self, state: RunState) -> None:
        _member(state, self.member_id).unowned = set(self.champions)


class StarterOffered(EffectBase):
    type: Literal["starter_offered"] = "starter_offered"
    member_id: str
    champions: list[int]

    def apply(self, state: RunState) -> None:
        _member(state, self.member_id).starter_offer = list(self.champions)


class ChampionAcquired(EffectBase):
    type: Literal["champion_acquired"] = "champion_acquired"
    member_id: str
    champion: int
    source: AcquisitionSource
    match_id: str | None = None

    def apply(self, state: RunState) -> None:
        member = _member(state, self.member_id)
        member.roster[self.champion] = RosterEntry(
            champion=self.champion, source=self.source, acquired_match_id=self.match_id
        )
        if self.source is AcquisitionSource.STARTER:
            member.starter_offer = None


class ChampionDied(EffectBase):
    type: Literal["champion_died"] = "champion_died"
    member_id: str
    champion: int
    reason: DeathReason
    match_id: str | None = None

    def apply(self, state: RunState) -> None:
        entry = _member(state, self.member_id).roster[self.champion]
        entry.status = ChampionStatus.DEAD
        entry.died_match_id = self.match_id
        entry.death_reason = self.reason


class MemberEliminated(EffectBase):
    type: Literal["member_eliminated"] = "member_eliminated"
    member_id: str

    def apply(self, state: RunState) -> None:
        _member(state, self.member_id).eliminated = True


class RunEnded(EffectBase):
    type: Literal["run_ended"] = "run_ended"
    reason: str

    def apply(self, state: RunState) -> None:
        state.status = RunStatus.FINISHED
        state.end_reason = self.reason


# --- Parties ------------------------------------------------------------------------------


class GameTypeDetermined(EffectBase):
    """Le type de la partie est figé. `live=False` : partie rattrapée après coup."""

    type: Literal["game_type_determined"] = "game_type_determined"
    member_id: str
    match_id: str
    ordinal: int
    game_type: GameType
    champion: int
    live: bool

    def apply(self, state: RunState) -> None:
        _member(state, self.member_id).pending[self.match_id] = PendingGame(
            match_id=self.match_id,
            ordinal=self.ordinal,
            game_type=self.game_type,
            champion=self.champion,
            live=self.live,
        )


class OffRosterWarning(EffectBase):
    """Alerte en direct : le joueur est en partie avec un champion qui n'est pas vivant."""

    type: Literal["off_roster_warning"] = "off_roster_warning"
    member_id: str
    match_id: str
    champion: int


class GameCounted(EffectBase):
    type: Literal["game_counted"] = "game_counted"
    scope: str
    ordinal: int

    def apply(self, state: RunState) -> None:
        state.counters[self.scope] = max(state.counters.get(self.scope, 0), self.ordinal)


class PenaltyApplied(EffectBase):
    type: Literal["penalty_applied"] = "penalty_applied"
    member_id: str
    match_id: str
    penalty: str
    champion: int | None = None


class CapturesCancelled(EffectBase):
    type: Literal["captures_cancelled"] = "captures_cancelled"
    member_id: str
    match_id: str
    reason: str


class WheelSpun(EffectBase):
    type: Literal["wheel_spun"] = "wheel_spun"
    member_id: str
    match_id: str
    candidates: list[int]
    weights: list[float]
    result: int


class WheelSkipped(EffectBase):
    type: Literal["wheel_skipped"] = "wheel_skipped"
    member_id: str
    match_id: str
    reason: Literal["no_kills", "no_eligible"]


class GameRecorded(EffectBase):
    """Récapitulatif final d'une partie : alimente l'historique et les stats."""

    type: Literal["game_recorded"] = "game_recorded"
    member_id: str
    match_id: str
    status: Literal["valid", "invalid", "ignored", "cancelled"]
    reason: str | None = None
    champion: int | None = None
    queue_id: int | None = None
    win: bool | None = None
    game_type: GameType | None = None
    ordinal: int | None = None
    live: bool | None = None
    kills: dict[int, int] = Field(default_factory=dict[int, int])
    captured: list[int] = Field(default_factory=list[int])
    manual: bool = False

    def apply(self, state: RunState) -> None:
        member = _member(state, self.member_id)
        member.pending.pop(self.match_id, None)
        member.resolved.add(self.match_id)


# --- Hasard -------------------------------------------------------------------------------


class DrawMade(EffectBase):
    """Trace d'un tirage aléatoire, recalculable à partir de la graine et du contexte."""

    type: Literal["draw_made"] = "draw_made"
    kind: Literal["starter", "drop", "wheel", "penalty"]
    context: str
    candidates: list[int]
    weights: list[float] | None = None
    probability: float | None = None
    values: list[float]
    result: list[int]


Effect = Annotated[
    MemberAdded
    | RunActivated
    | UnownedListSet
    | StarterOffered
    | ChampionAcquired
    | ChampionDied
    | MemberEliminated
    | RunEnded
    | GameTypeDetermined
    | OffRosterWarning
    | GameCounted
    | PenaltyApplied
    | CapturesCancelled
    | WheelSpun
    | WheelSkipped
    | GameRecorded
    | DrawMade,
    Field(discriminator="type"),
]

EFFECT_ADAPTER: TypeAdapter[Effect] = TypeAdapter(Effect)
