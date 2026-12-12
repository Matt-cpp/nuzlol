"""Starter : chaque membre reçoit N champions au hasard et en choisit un."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from nuzlol.engine.context import Context
from nuzlol.engine.effects import ChampionAcquired, StarterOffered
from nuzlol.engine.errors import RuleViolation
from nuzlol.engine.events import MemberJoined, RunStarted, StarterChosen
from nuzlol.engine.registry import Phase, Rule, on
from nuzlol.engine.rules.unowned import excluded_champions
from nuzlol.engine.state import AcquisitionSource, MemberState, RunStatus


class StarterConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", title="Starter")

    pool_size: int = Field(
        default=3, ge=1, le=20, description="Nombre de champions proposés au début d'une run"
    )


class Starter(Rule):
    key = "starter"
    title = "Starter"
    config_model = StarterConfig

    def _offer(self, ctx: Context, member: MemberState) -> None:
        excluded = excluded_champions(ctx, member)
        candidates = [c for c in ctx.state.champion_pool if c not in excluded]
        if not candidates:
            raise RuleViolation(
                "empty_starter_pool", f"Aucun champion disponible pour {member.member_id}"
            )
        size = ctx.cfg(StarterConfig).pool_size
        offer = ctx.sample("starter", f"starter:{member.member_id}", candidates, size)
        ctx.emit(StarterOffered(member_id=member.member_id, champions=offer))

    @on(RunStarted, Phase.ASSIGN)
    def offer_all(self, ctx: Context, event: RunStarted) -> None:
        for member_id in sorted(ctx.state.members):
            self._offer(ctx, ctx.state.members[member_id])

    @on(MemberJoined, Phase.ASSIGN)
    def offer_late_joiner(self, ctx: Context, event: MemberJoined) -> None:
        if ctx.state.status is RunStatus.ACTIVE:
            self._offer(ctx, ctx.member(event.member_id))

    @on(StarterChosen, Phase.VALIDATE)
    def choose(self, ctx: Context, event: StarterChosen) -> None:
        member = ctx.member(event.member_id)
        if ctx.state.status is not RunStatus.ACTIVE:
            raise RuleViolation("run_not_active", "La run n'est pas en cours")
        if member.has_started:
            raise RuleViolation("starter_already_chosen", "Le starter est déjà choisi")
        if member.starter_offer is None or event.champion not in member.starter_offer:
            raise RuleViolation("starter_not_offered", "Ce champion ne fait pas partie du tirage")
        ctx.emit(
            ChampionAcquired(
                member_id=member.member_id,
                champion=event.champion,
                source=AcquisitionSource.STARTER,
            )
        )
