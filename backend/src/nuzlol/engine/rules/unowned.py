"""Champions non possédés en jeu.

L'API Riot n'expose pas les champions achetés. Chaque joueur déclare sur son profil la liste
des champions qu'il ne possède pas ; ils sont exclus des starters, des drops et de la roue.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from nuzlol.engine.context import Context
from nuzlol.engine.effects import UnownedListSet
from nuzlol.engine.events import UnownedListUpdated
from nuzlol.engine.registry import Phase, Rule, on
from nuzlol.engine.state import MemberState


class UnownedConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", title="Champions non possédés")

    respect_list: bool = Field(
        default=True,
        description="Exclure des tirages les champions que le joueur déclare ne pas posséder",
    )


def excluded_champions(ctx: Context, member: MemberState) -> set[int]:
    return set(member.unowned) if ctx.cfg(UnownedConfig).respect_list else set()


def is_capturable(ctx: Context, member: MemberState, champion: int) -> bool:
    """Un champion déjà possédé (vivant ou mort) ou non possédé en jeu n'est pas capturable."""
    if champion in member.roster:
        return False
    return champion not in excluded_champions(ctx, member)


class UnownedList(Rule):
    key = "unowned"
    title = "Champions non possédés"
    config_model = UnownedConfig

    @on(UnownedListUpdated, Phase.VALIDATE)
    def update(self, ctx: Context, event: UnownedListUpdated) -> None:
        ctx.member(event.member_id)
        ctx.emit(UnownedListSet(member_id=event.member_id, champions=sorted(set(event.champions))))
