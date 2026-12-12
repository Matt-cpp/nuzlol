"""Cycle de vie : arrivée des membres, lancement de la run."""

from __future__ import annotations

from nuzlol.engine.context import Context
from nuzlol.engine.effects import MemberAdded, RunActivated
from nuzlol.engine.errors import RuleViolation
from nuzlol.engine.events import MemberJoined, RunStarted
from nuzlol.engine.registry import Phase, Rule, on
from nuzlol.engine.state import RunKind, RunStatus


class Lifecycle(Rule):
    key = "lifecycle"
    title = "Cycle de vie de la run"

    @on(MemberJoined, Phase.VALIDATE)
    def add_member(self, ctx: Context, event: MemberJoined) -> None:
        state = ctx.state
        if state.status is RunStatus.FINISHED:
            raise RuleViolation("run_finished", "La run est terminée")
        if event.member_id in state.members:
            raise RuleViolation("already_member", "Ce joueur est déjà membre de la run")
        if state.kind is RunKind.SOLO and state.members:
            raise RuleViolation("solo_run_full", "Une run solo n'a qu'un seul joueur")
        ctx.emit(MemberAdded(member_id=event.member_id, unowned=sorted(set(event.unowned))))

    @on(RunStarted, Phase.VALIDATE)
    def start(self, ctx: Context, event: RunStarted) -> None:
        if ctx.state.status is not RunStatus.LOBBY:
            raise RuleViolation("already_started", "La run est déjà lancée")
        if not ctx.state.members:
            raise RuleViolation("no_members", "Impossible de lancer une run sans joueur")
        if not event.champion_pool:
            raise RuleViolation("empty_pool", "Le pool de champions est vide")
        ctx.emit(RunActivated(champion_pool=event.champion_pool))
