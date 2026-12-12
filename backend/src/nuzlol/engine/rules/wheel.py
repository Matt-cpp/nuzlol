"""Roue de capture : en fin de partie de capture, parmi les champions tués par le joueur.

Sans kill, la roue ne tourne pas. Les champions déjà possédés, morts, non possédés en jeu ou
obtenus par drop dans la même partie sont retirés de la roue.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from nuzlol.engine.context import Context
from nuzlol.engine.effects import ChampionAcquired, WheelSkipped, WheelSpun
from nuzlol.engine.events import GameFinished
from nuzlol.engine.registry import Phase, Rule, on
from nuzlol.engine.rules.unowned import is_capturable
from nuzlol.engine.state import AcquisitionSource, GameType


class WheelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", title="Roue de capture")

    weighting: Literal["kills", "uniform"] = Field(
        default="kills",
        description="kills : chaque champion pèse son nombre de kills ; uniform : poids égaux",
    )


class Wheel(Rule):
    key = "wheel"
    title = "Roue de capture"
    config_model = WheelConfig

    @on(GameFinished, Phase.CAPTURE, order=20)
    def spin(self, ctx: Context, event: GameFinished) -> None:
        game = ctx.require_game()
        if game.game_type is not GameType.CAPTURE or not game.captures_allowed:
            return
        killed = {c: n for c, n in event.kills.items() if n > 0}
        if not killed:
            ctx.emit(_skipped(event, "no_kills"))
            return
        member = ctx.member(event.member_id)
        candidates = sorted(c for c in killed if is_capturable(ctx, member, c))
        if not candidates:
            ctx.emit(_skipped(event, "no_eligible"))
            return
        by_kills = ctx.cfg(WheelConfig).weighting == "kills"
        weights = [float(killed[c]) if by_kills else 1.0 for c in candidates]
        result = ctx.pick("wheel", f"wheel:{event.match_id}:{event.member_id}", candidates, weights)
        ctx.emit(
            WheelSpun(
                member_id=event.member_id,
                match_id=event.match_id,
                candidates=candidates,
                weights=weights,
                result=result,
            )
        )
        game.captured.append(result)
        ctx.emit(
            ChampionAcquired(
                member_id=event.member_id,
                champion=result,
                source=AcquisitionSource.WHEEL,
                match_id=event.match_id,
            )
        )


def _skipped(event: GameFinished, reason: Literal["no_kills", "no_eligible"]) -> WheelSkipped:
    return WheelSkipped(member_id=event.member_id, match_id=event.match_id, reason=reason)
