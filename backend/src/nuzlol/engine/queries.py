"""Lectures dérivées de l'état, pour l'affichage (« Prochaine partie : capture »)."""

from __future__ import annotations

from pydantic import BaseModel

from nuzlol.engine.rules.game_type import (
    GameTypeConfig,
    game_type_for,
    games_until_capture,
    next_ordinal,
)
from nuzlol.engine.ruleset import Ruleset
from nuzlol.engine.state import GameType, PendingGame, RunState


class NextGameInfo(BaseModel):
    ordinal: int
    game_type: GameType
    games_until_capture: int
    current: PendingGame | None = None


def next_game(state: RunState, ruleset: Ruleset, member_id: str) -> NextGameInfo:
    """Type de la prochaine partie du membre, et la partie en cours s'il y en a une."""
    cfg = ruleset.section(GameTypeConfig)
    member = state.members[member_id]
    ordinal = next_ordinal(cfg, state, member)
    current = max(member.pending.values(), key=lambda p: p.ordinal, default=None)
    return NextGameInfo(
        ordinal=ordinal,
        game_type=game_type_for(cfg, ordinal),
        games_until_capture=games_until_capture(cfg, ordinal),
        current=current,
    )
