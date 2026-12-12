"""Récapitulatif de chaque partie traitée (historique, stats, idempotence)."""

from __future__ import annotations

from nuzlol.engine.context import Context
from nuzlol.engine.effects import GameRecorded
from nuzlol.engine.events import GameCancelled, GameFinished
from nuzlol.engine.registry import Phase, Rule, on


class History(Rule):
    key = "history"
    title = "Historique des parties"

    @on(GameFinished, Phase.RECORD)
    def record_finished(self, ctx: Context, event: GameFinished) -> None:
        game = ctx.require_game()
        pending = ctx.member(event.member_id).pending.get(event.match_id)
        status = game.status
        assert status in ("valid", "invalid", "ignored"), status
        ctx.emit(
            GameRecorded(
                member_id=event.member_id,
                match_id=event.match_id,
                status=status,
                reason=game.reason,
                champion=event.champion,
                queue_id=event.queue_id,
                win=event.win,
                game_type=game.game_type or (pending.game_type if pending else None),
                ordinal=game.ordinal or (pending.ordinal if pending else None),
                live=game.live if game.live is not None else (pending.live if pending else None),
                kills={c: n for c, n in sorted(event.kills.items()) if n > 0},
                captured=list(game.captured),
                manual=event.manual,
            )
        )

    @on(GameCancelled, Phase.RECORD)
    def record_cancelled(self, ctx: Context, event: GameCancelled) -> None:
        pending = ctx.member(event.member_id).pending[event.match_id]
        ctx.emit(
            GameRecorded(
                member_id=event.member_id,
                match_id=event.match_id,
                status="cancelled",
                reason=event.reason,
                champion=pending.champion,
                game_type=pending.game_type,
                ordinal=pending.ordinal,
                live=pending.live,
            )
        )
