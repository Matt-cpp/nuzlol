"""Diffusion des effets après commit (temps réel). L'implémentation Redis vient à l'étape 4."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Protocol

from nuzlol.engine.effects import EffectBase


class EffectPublisher(Protocol):
    async def published(self, run_id: uuid.UUID, seq: int, effects: Sequence[EffectBase]) -> None:
        """Nouveaux effets, après commit de l'événement `seq`."""
        ...

    async def rebuilt(self, run_id: uuid.UUID) -> None:
        """La run a été reconstruite (correction) : les clients rechargent tout."""
        ...


class NullPublisher:
    async def published(self, run_id: uuid.UUID, seq: int, effects: Sequence[EffectBase]) -> None:
        return None

    async def rebuilt(self, run_id: uuid.UUID) -> None:
        return None


class RecordingPublisher:
    """Garde les notifications en mémoire (tests)."""

    def __init__(self) -> None:
        self.messages: list[tuple[uuid.UUID, int | None, list[EffectBase]]] = []

    async def published(self, run_id: uuid.UUID, seq: int, effects: Sequence[EffectBase]) -> None:
        self.messages.append((run_id, seq, list(effects)))

    async def rebuilt(self, run_id: uuid.UUID) -> None:
        self.messages.append((run_id, None, []))
