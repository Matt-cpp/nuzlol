"""Vérification a posteriori des tirages, une fois la graine révélée (fin de run)."""

from __future__ import annotations

from nuzlol.engine.effects import DrawMade
from nuzlol.engine.rng import Rng


def recompute(rng: Rng, draw: DrawMade) -> DrawMade:
    """Refait le tirage décrit par `draw` (mêmes candidats, même contexte)."""
    if draw.probability is not None:
        (subject,) = draw.candidates
        success, value = rng.roll(draw.context, draw.probability)
        return draw.model_copy(update={"values": [value], "result": [subject] if success else []})
    if draw.weights is not None:
        result, value = rng.weighted_choice(draw.context, draw.candidates, draw.weights)
        return draw.model_copy(update={"values": [value], "result": [result]})
    result, values = rng.sample(draw.context, draw.candidates, len(draw.result))
    return draw.model_copy(update={"values": values, "result": result})


def verify_draw(rng: Rng, draw: DrawMade) -> bool:
    return recompute(rng, draw) == draw
