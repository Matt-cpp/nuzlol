"""Contexte de traitement d'un événement, passé à chaque handler."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, TypeVar

from pydantic import BaseModel

from nuzlol.engine.effects import DrawMade, EffectBase
from nuzlol.engine.errors import RuleViolation
from nuzlol.engine.rng import Rng
from nuzlol.engine.ruleset import Ruleset
from nuzlol.engine.state import GameType, MemberState, RunState

T = TypeVar("T", bound=BaseModel)
GameStatus = Literal["pending", "valid", "invalid", "ignored", "cancelled"]
DrawKind = Literal["starter", "drop", "wheel", "penalty"]


@dataclass
class GameContext:
    """Ce que les règles apprennent sur une partie en cours de traitement."""

    member_id: str
    match_id: str
    status: GameStatus = "pending"
    reason: str | None = None
    game_type: GameType | None = None
    ordinal: int | None = None
    live: bool | None = None
    captures_allowed: bool = True
    captured: list[int] = field(default_factory=list[int])


@dataclass
class Context:
    state: RunState
    ruleset: Ruleset
    rng: Rng
    effects: list[EffectBase] = field(default_factory=list[EffectBase])
    game: GameContext | None = None
    halted: bool = False

    # --- Effets ---------------------------------------------------------------------------

    def emit(self, effect: EffectBase) -> None:
        effect.apply(self.state)
        self.effects.append(effect)

    def halt(self) -> None:
        """Les phases restantes sont sautées, sauf RECORD et END."""
        self.halted = True

    def discard_game(self, status: Literal["invalid", "ignored"], reason: str) -> None:
        game = self.require_game()
        game.status = status
        game.reason = reason
        self.halt()

    # --- Accès ----------------------------------------------------------------------------

    def cfg(self, model: type[T]) -> T:
        return self.ruleset.section(model)

    def member(self, member_id: str) -> MemberState:
        member = self.state.members.get(member_id)
        if member is None:
            raise RuleViolation("unknown_member", f"Membre inconnu : {member_id}")
        return member

    def require_game(self) -> GameContext:
        if self.game is None:
            raise RuntimeError("Aucune partie en cours de traitement")
        return self.game

    # --- Hasard (chaque tirage est tracé) ---------------------------------------------------

    def roll(self, kind: DrawKind, context: str, probability: float, subject: int) -> bool:
        success, value = self.rng.roll(context, probability)
        self.emit(
            DrawMade(
                kind=kind,
                context=context,
                candidates=[subject],
                probability=probability,
                values=[value],
                result=[subject] if success else [],
            )
        )
        return success

    def pick(
        self, kind: DrawKind, context: str, candidates: Sequence[int], weights: Sequence[float]
    ) -> int:
        result, value = self.rng.weighted_choice(context, candidates, weights)
        self.emit(
            DrawMade(
                kind=kind,
                context=context,
                candidates=list(candidates),
                weights=list(weights),
                values=[value],
                result=[result],
            )
        )
        return result

    def sample(self, kind: DrawKind, context: str, candidates: Sequence[int], k: int) -> list[int]:
        result, values = self.rng.sample(context, candidates, k)
        self.emit(
            DrawMade(
                kind=kind,
                context=context,
                candidates=list(candidates),
                values=values,
                result=result,
            )
        )
        return result
