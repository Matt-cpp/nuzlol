"""Recevabilité d'une partie : idempotence, état de la run et du membre, remakes."""

from __future__ import annotations

from nuzlol.engine.context import Context
from nuzlol.engine.errors import AlreadyProcessed, RuleViolation
from nuzlol.engine.events import GameCancelled, GameDetected, GameFinished
from nuzlol.engine.registry import Phase, Rule, on
from nuzlol.engine.state import MemberState, RunStatus


def _inactive_reason(ctx: Context, member: MemberState) -> str | None:
    if ctx.state.status is not RunStatus.ACTIVE:
        return "run_inactive"
    if not member.has_started:
        return "no_starter"
    if member.eliminated:
        return "member_eliminated"
    return None


class GameValidity(Rule):
    key = "game_validity"
    title = "Recevabilité des parties"

    @on(GameDetected, Phase.VALIDATE, order=0)
    def detected(self, ctx: Context, event: GameDetected) -> None:
        member = ctx.member(event.member_id)
        already_known = event.match_id in member.pending or event.match_id in member.resolved
        # Une détection répétée ou hors run est simplement ignorée, sans trace.
        if already_known or _inactive_reason(ctx, member) is not None:
            ctx.halt()

    @on(GameFinished, Phase.VALIDATE, order=0)
    def finished(self, ctx: Context, event: GameFinished) -> None:
        member = ctx.member(event.member_id)
        if event.match_id in member.resolved:
            raise AlreadyProcessed(event.match_id)
        reason = _inactive_reason(ctx, member)
        if reason is not None:
            ctx.discard_game("ignored", reason)

    @on(GameFinished, Phase.VALIDATE, order=20)
    def remake(self, ctx: Context, event: GameFinished) -> None:
        if event.remake:
            ctx.discard_game("ignored", "remake")

    @on(GameCancelled, Phase.VALIDATE)
    def cancelled(self, ctx: Context, event: GameCancelled) -> None:
        member = ctx.member(event.member_id)
        if event.match_id in member.resolved:
            raise AlreadyProcessed(event.match_id)
        if event.match_id not in member.pending:
            raise RuleViolation("not_pending", f"Aucune partie {event.match_id} en attente")
        game = ctx.require_game()
        game.status = "cancelled"
        game.reason = event.reason
        ctx.halt()
