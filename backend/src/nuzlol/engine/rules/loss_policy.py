"""Captures en cas de défaite : gardées ou annulées."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from nuzlol.engine.context import Context
from nuzlol.engine.effects import CapturesCancelled
from nuzlol.engine.events import GameFinished
from nuzlol.engine.registry import Phase, Rule, on


class LossConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", title="Défaite")

    keep_captures: bool = Field(
        default=False,
        description=(
            "Garder les captures (drops et roue) obtenues pendant une partie perdue. "
            "Si non (règle Nuzlocke classique), elles sont annulées"
        ),
    )


class LossPolicy(Rule):
    key = "loss"
    title = "Défaite"
    config_model = LossConfig

    @on(GameFinished, Phase.CAPTURE, order=0)
    def gate(self, ctx: Context, event: GameFinished) -> None:
        if event.win or ctx.cfg(LossConfig).keep_captures:
            return
        ctx.require_game().captures_allowed = False
        ctx.emit(
            CapturesCancelled(member_id=event.member_id, match_id=event.match_id, reason="loss")
        )
