"""Élimination d'un membre (plus aucun champion vivant) et fin de run (tous éliminés)."""

from __future__ import annotations

from nuzlol.engine.context import Context
from nuzlol.engine.effects import MemberEliminated, RunEnded
from nuzlol.engine.events import GameFinished
from nuzlol.engine.registry import Phase, Rule, on
from nuzlol.engine.state import RunStatus


class RunEnd(Rule):
    key = "run_end"
    title = "Fin de run"

    @on(GameFinished, Phase.END)
    def check(self, ctx: Context, event: GameFinished) -> None:
        state = ctx.state
        for member_id in sorted(state.members):
            member = state.members[member_id]
            if member.has_started and not member.eliminated and not member.alive:
                ctx.emit(MemberEliminated(member_id=member_id))
        if state.status is RunStatus.ACTIVE and all(m.eliminated for m in state.members.values()):
            ctx.emit(RunEnded(reason="all_members_eliminated"))
