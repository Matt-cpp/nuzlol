"""Partie jouée avec un champion hors roster ou mort : invalide, pénalité facultative."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from nuzlol.engine.context import Context
from nuzlol.engine.effects import ChampionDied, OffRosterWarning, PenaltyApplied
from nuzlol.engine.events import GameDetected, GameFinished
from nuzlol.engine.registry import Phase, Rule, on
from nuzlol.engine.state import DeathReason

PENALTY_KILL_RANDOM = "kill_random_champion"


class OffRosterConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", title="Champion hors roster")

    kill_random_champion: bool = Field(
        default=False,
        description=(
            "Si le joueur joue un champion hors roster ou mort, un champion vivant de son "
            "roster, tiré au hasard, meurt"
        ),
    )


class OffRoster(Rule):
    key = "off_roster"
    title = "Champion hors roster"
    config_model = OffRosterConfig

    @on(GameDetected, Phase.CHECK)
    def warn(self, ctx: Context, event: GameDetected) -> None:
        if not ctx.member(event.member_id).is_alive(event.champion):
            ctx.emit(
                OffRosterWarning(
                    member_id=event.member_id, match_id=event.match_id, champion=event.champion
                )
            )

    @on(GameFinished, Phase.CHECK)
    def check(self, ctx: Context, event: GameFinished) -> None:
        member = ctx.member(event.member_id)
        if member.is_alive(event.champion):
            return
        ctx.discard_game("invalid", "champion_not_alive")
        alive = member.alive
        if not ctx.cfg(OffRosterConfig).kill_random_champion or not alive:
            return
        victim = ctx.pick(
            "penalty", f"penalty:{event.match_id}:{event.member_id}", alive, [1.0] * len(alive)
        )
        ctx.emit(
            ChampionDied(
                member_id=event.member_id,
                champion=victim,
                reason=DeathReason.PENALTY,
                match_id=event.match_id,
            )
        )
        ctx.emit(
            PenaltyApplied(
                member_id=event.member_id,
                match_id=event.match_id,
                penalty=PENALTY_KILL_RANDOM,
                champion=victim,
            )
        )
