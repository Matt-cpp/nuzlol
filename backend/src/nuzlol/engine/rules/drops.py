"""Drops : tuer un champion ennemi donne une chance de capturer ce champion.

Les kills sont lus dans la timeline à la fin de la partie et additionnés par champion :
un seul tirage par champion tué, dont la probabilité augmente avec le nombre de kills.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from nuzlol.engine.context import Context
from nuzlol.engine.effects import ChampionAcquired
from nuzlol.engine.events import GameFinished
from nuzlol.engine.registry import Phase, Rule, on
from nuzlol.engine.rules.unowned import is_capturable
from nuzlol.engine.state import AcquisitionSource, GameType


class DropsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", title="Drops")

    enabled: bool = Field(default=True, description="Activer les drops sur kill")
    chance_per_kill: float = Field(
        default=0.05, ge=0.0, le=1.0, description="Probabilité de drop apportée par chaque kill"
    )
    formula: Literal["linear", "compound"] = Field(
        default="linear",
        description=(
            "Calcul de la chance selon le nombre de kills sur un même champion "
            "(linear : chance × kills ; compound : 1 − (1 − chance)^kills)"
        ),
    )
    max_chance: float = Field(
        default=1.0, ge=0.0, le=1.0, description="Plafond de probabilité pour un champion"
    )
    in_capture_games: bool = Field(
        default=True, description="Drops possibles aussi en partie de capture"
    )
    max_per_game: int | None = Field(
        default=None, ge=1, description="Nombre maximal de drops par partie (vide : illimité)"
    )


def drop_chance(cfg: DropsConfig, kills: int) -> float:
    if kills <= 0:
        return 0.0
    if cfg.formula == "linear":
        chance = cfg.chance_per_kill * kills
    else:
        chance = 1.0 - (1.0 - cfg.chance_per_kill) ** kills
    return min(cfg.max_chance, chance)


class Drops(Rule):
    key = "drops"
    title = "Drops"
    config_model = DropsConfig

    @on(GameFinished, Phase.CAPTURE, order=10)
    def roll_drops(self, ctx: Context, event: GameFinished) -> None:
        cfg = ctx.cfg(DropsConfig)
        game = ctx.require_game()
        if not cfg.enabled or not game.captures_allowed:
            return
        if game.game_type is GameType.CAPTURE and not cfg.in_capture_games:
            return
        member = ctx.member(event.member_id)
        dropped = 0
        for champion in sorted(event.kills):
            if cfg.max_per_game is not None and dropped >= cfg.max_per_game:
                break
            chance = drop_chance(cfg, event.kills[champion])
            if chance <= 0 or not is_capturable(ctx, member, champion):
                continue
            context = f"drop:{event.match_id}:{event.member_id}:{champion}"
            if ctx.roll("drop", context, chance, champion):
                dropped += 1
                game.captured.append(champion)
                ctx.emit(
                    ChampionAcquired(
                        member_id=event.member_id,
                        champion=champion,
                        source=AcquisitionSource.DROP,
                        match_id=event.match_id,
                    )
                )
