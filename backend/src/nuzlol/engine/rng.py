"""Hasard déterministe et vérifiable.

Chaque tirage vaut `HMAC-SHA256(graine, contexte)`. Le contexte est une chaîne stable qui
décrit le tirage (ex. `drop:EUW1_123:membre-42:157`). Conséquences :

- rejouer le journal d'une run redonne exactement les mêmes tirages ;
- l'ordre des tirages n'a pas d'influence : chaque tirage ne dépend que de son contexte ;
- en publiant `sha256(graine)` au lancement puis la graine à la fin, n'importe qui peut
  recalculer tous les tirages (commit-reveal).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from collections.abc import Sequence

_UNIT_BITS = 53  # précision d'un double


def new_seed() -> bytes:
    return secrets.token_bytes(32)


def seed_commitment(seed: bytes) -> str:
    return hashlib.sha256(seed).hexdigest()


class Rng:
    def __init__(self, seed: bytes) -> None:
        if len(seed) < 16:
            raise ValueError("La graine doit faire au moins 16 octets")
        self._seed = seed

    def unit(self, context: str) -> float:
        """Nombre dans [0, 1), entièrement déterminé par (graine, contexte)."""
        digest = hmac.new(self._seed, context.encode("utf-8"), hashlib.sha256).digest()
        bits = int.from_bytes(digest[:8], "big") >> (64 - _UNIT_BITS)
        return bits / (1 << _UNIT_BITS)

    def roll(self, context: str, probability: float) -> tuple[bool, float]:
        value = self.unit(context)
        return value < probability, value

    def weighted_choice(
        self, context: str, items: Sequence[int], weights: Sequence[float]
    ) -> tuple[int, float]:
        if not items or len(items) != len(weights):
            raise ValueError("Tirage pondéré : candidats et poids invalides")
        if any(w < 0 for w in weights):
            raise ValueError("Tirage pondéré : poids négatif")
        total = sum(weights)
        if total <= 0:
            raise ValueError("Tirage pondéré : somme des poids nulle")
        value = self.unit(context)
        target = value * total
        cumulative = 0.0
        for item, weight in zip(items, weights, strict=True):
            cumulative += weight
            if target < cumulative:
                return item, value
        # Arrondi flottant : on retombe sur le dernier candidat de poids non nul.
        last = next(i for i, w in zip(reversed(items), reversed(weights), strict=True) if w > 0)
        return last, value

    def sample(self, context: str, items: Sequence[int], k: int) -> tuple[list[int], list[float]]:
        """Tire `k` éléments distincts (Fisher-Yates partiel)."""
        pool = list(items)
        k = min(k, len(pool))
        values: list[float] = []
        for i in range(k):
            value = self.unit(f"{context}#{i}")
            values.append(value)
            j = i + int(value * (len(pool) - i))
            pool[i], pool[j] = pool[j], pool[i]
        return pool[:k], values
