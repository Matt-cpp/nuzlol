"""Moteur de règles Nuzlocke LoL.

Pur : aucune entrée/sortie (ni base de données, ni HTTP, ni horloge). Il reçoit un état, un
événement, le ruleset figé de la run et un générateur aléatoire déterministe, et renvoie le
nouvel état et la liste des effets produits.
"""

from nuzlol.engine.core import Outcome, process, replay
from nuzlol.engine.errors import AlreadyProcessed, RuleViolation
from nuzlol.engine.queries import NextGameInfo, next_game
from nuzlol.engine.rng import Rng, new_seed, seed_commitment
from nuzlol.engine.ruleset import Ruleset, ruleset_json_schema
from nuzlol.engine.state import RunKind, RunState

__all__ = [
    "AlreadyProcessed",
    "NextGameInfo",
    "Outcome",
    "Rng",
    "RuleViolation",
    "Ruleset",
    "RunKind",
    "RunState",
    "new_seed",
    "next_game",
    "process",
    "replay",
    "ruleset_json_schema",
    "seed_commitment",
]
