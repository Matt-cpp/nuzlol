"""Point d'entrée du moteur : `process` (un événement) et `replay` (un journal)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from nuzlol.engine.context import Context, GameContext
from nuzlol.engine.effects import EffectBase
from nuzlol.engine.events import EventBase, GameEventBase
from nuzlol.engine.registry import ALWAYS_RUN_FROM, get_registry
from nuzlol.engine.rng import Rng
from nuzlol.engine.ruleset import Ruleset
from nuzlol.engine.state import RunState


@dataclass(frozen=True)
class Outcome:
    state: RunState
    effects: tuple[EffectBase, ...]


def process(state: RunState, event: EventBase, ruleset: Ruleset, rng: Rng) -> Outcome:
    """Applique un événement. Fonction pure : `state` n'est pas modifié.

    Lève `RuleViolation` si l'événement est refusé (rien n'est alors appliqué).
    """
    ctx = Context(state=state.model_copy(deep=True), ruleset=ruleset, rng=rng)
    if isinstance(event, GameEventBase):
        ctx.game = GameContext(member_id=event.member_id, match_id=event.match_id)
    for handler in get_registry().handlers_for(type(event)):
        if ctx.halted and handler.phase < ALWAYS_RUN_FROM:
            continue
        handler.fn(ctx, event)
    return Outcome(state=ctx.state, effects=tuple(ctx.effects))


def replay(
    initial: RunState, events: Iterable[EventBase], ruleset: Ruleset, rng: Rng
) -> tuple[RunState, list[Outcome]]:
    """Rejoue un journal complet (reconstruction de projection, correction manuelle…)."""
    state = initial
    outcomes: list[Outcome] = []
    for event in events:
        outcome = process(state, event, ruleset, rng)
        outcomes.append(outcome)
        state = outcome.state
    return state, outcomes
