"""Mort : perdre une partie tue le champion joué."""

from __future__ import annotations

from nuzlol.engine.context import Context
from nuzlol.engine.effects import ChampionDied
from nuzlol.engine.events import GameFinished
from nuzlol.engine.registry import Phase, Rule, on
from nuzlol.engine.state import DeathReason


class Death(Rule):
    key = "death"
    title = "Mort du champion"

    @on(GameFinished, Phase.DEATH)
    def die_on_loss(self, ctx: Context, event: GameFinished) -> None:
        if event.win:
            return
        ctx.emit(
            ChampionDied(
                member_id=event.member_id,
                champion=event.champion,
                reason=DeathReason.LOSS,
                match_id=event.match_id,
            )
        )
