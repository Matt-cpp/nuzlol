"""Files de jeu prises en compte."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from nuzlol.engine.context import Context
from nuzlol.engine.events import GameDetected, GameFinished
from nuzlol.engine.registry import Phase, Rule, on

NORMAL_DRAFT = 400
RANKED_SOLO_DUO = 420
RANKED_FLEX = 440


class QueuesConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", title="Files comptées")

    allowed: list[int] = Field(
        default_factory=lambda: [NORMAL_DRAFT, RANKED_SOLO_DUO, RANKED_FLEX],
        min_length=1,
        description="queueId Riot comptés (400 Normal Draft, 420 Solo/Duo, 440 Flex)",
    )


class Queues(Rule):
    key = "queues"
    title = "Files comptées"
    config_model = QueuesConfig

    @on(GameDetected, Phase.VALIDATE, order=10)
    def detected(self, ctx: Context, event: GameDetected) -> None:
        if event.queue_id not in ctx.cfg(QueuesConfig).allowed:
            ctx.halt()

    @on(GameFinished, Phase.VALIDATE, order=10)
    def finished(self, ctx: Context, event: GameFinished) -> None:
        if event.queue_id not in ctx.cfg(QueuesConfig).allowed:
            ctx.discard_game("ignored", "queue_not_counted")
