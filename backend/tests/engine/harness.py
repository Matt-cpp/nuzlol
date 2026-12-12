"""Outils de test : pilote le moteur comme le ferait le service applicatif."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, TypeVar

from nuzlol.engine import Rng, Ruleset, RunKind, RunState, process
from nuzlol.engine.effects import EffectBase
from nuzlol.engine.events import (
    EventBase,
    GameCancelled,
    GameDetected,
    GameFinished,
    MemberJoined,
    RunStarted,
    StarterChosen,
)

E = TypeVar("E", bound=EffectBase)

POOL = list(range(1, 41))  # 40 champions fictifs, clés 1..40
RANKED = 420
ARAM = 450


class ScriptedRng(Rng):
    """RNG piloté : valeur imposée selon le préfixe du contexte, sinon `default`.

    Avec la valeur par défaut (0.99), les drops échouent et la roue tombe sur le dernier
    candidat (plus grande clé).
    """

    def __init__(self, values: dict[str, float] | None = None, default: float = 0.99) -> None:
        super().__init__(b"\x00" * 32)
        self.values = dict(values or {})
        self.default = default

    def unit(self, context: str) -> float:
        for prefix, value in self.values.items():
            if context.startswith(prefix):
                return value
        return self.default


def ruleset(**sections: dict[str, Any]) -> Ruleset:
    data: dict[str, Any] = Ruleset.default().to_dict()
    for key, values in sections.items():
        data[key] = {**data[key], **values}
    return Ruleset.from_dict(data)


class Harness:
    def __init__(
        self,
        kind: RunKind = RunKind.SOLO,
        rules: Ruleset | None = None,
        rng: Rng | None = None,
    ) -> None:
        self.state = RunState.new("run-1", kind)
        self.rules = rules or Ruleset.default()
        self.rng = rng or ScriptedRng()
        self.log: list[EventBase] = []
        self.effects: list[EffectBase] = []
        self._match_seq = 0

    # --- Envoi --------------------------------------------------------------------------

    def send(self, event: EventBase) -> list[EffectBase]:
        outcome = process(self.state, event, self.rules, self.rng)
        self.state = outcome.state
        self.log.append(event)
        self.effects.extend(outcome.effects)
        return list(outcome.effects)

    def new_match_id(self) -> str:
        self._match_seq += 1
        return f"EUW1_{self._match_seq}"

    # --- Raccourcis ---------------------------------------------------------------------

    def setup(
        self,
        members: Sequence[str] = ("alice",),
        starters: dict[str, int] | None = None,
        pool: Sequence[int] = POOL,
    ) -> None:
        """Ajoute les membres, lance la run et choisit les starters.

        `starters` : champion imposé par membre (il doit faire partie du tirage, sinon on
        prend le premier champion proposé).
        """
        for member in members:
            self.send(MemberJoined(member_id=member))
        self.send(RunStarted(champion_pool=list(pool)))
        for member in members:
            offer = self.state.members[member].starter_offer
            assert offer
            wanted = (starters or {}).get(member)
            choice = wanted if wanted in offer else offer[0]
            self.send(StarterChosen(member_id=member, champion=choice))

    def give(self, member: str, *champions: int) -> None:
        """Ajoute directement des champions vivants au roster (mise en place de tests)."""
        from nuzlol.engine.effects import ChampionAcquired
        from nuzlol.engine.state import AcquisitionSource

        for champion in champions:
            ChampionAcquired(
                member_id=member, champion=champion, source=AcquisitionSource.DROP
            ).apply(self.state)

    def detect(
        self, member: str, champion: int, match_id: str | None = None, queue: int = RANKED
    ) -> tuple[str, list[EffectBase]]:
        match_id = match_id or self.new_match_id()
        effects = self.send(
            GameDetected(member_id=member, match_id=match_id, champion=champion, queue_id=queue)
        )
        return match_id, effects

    def finish(
        self,
        member: str,
        champion: int,
        *,
        win: bool,
        match_id: str | None = None,
        kills: dict[int, int] | None = None,
        queue: int = RANKED,
        remake: bool = False,
    ) -> list[EffectBase]:
        return self.send(
            GameFinished(
                member_id=member,
                match_id=match_id or self.new_match_id(),
                champion=champion,
                queue_id=queue,
                win=win,
                remake=remake,
                kills=kills or {},
            )
        )

    def play(self, member: str, champion: int, *, win: bool, **kwargs: Any) -> list[EffectBase]:
        """Détection puis fin de partie, comme en conditions réelles."""
        queue = kwargs.get("queue", RANKED)
        match_id, detected = self.detect(member, champion, queue=queue)
        return detected + self.finish(member, champion, win=win, match_id=match_id, **kwargs)

    def cancel(self, member: str, match_id: str) -> list[EffectBase]:
        return self.send(GameCancelled(member_id=member, match_id=match_id, reason="timeout"))

    # --- Lecture ------------------------------------------------------------------------

    def alive(self, member: str = "alice") -> list[int]:
        return self.state.members[member].alive

    def dead(self, member: str = "alice") -> list[int]:
        return self.state.members[member].dead

    def starter(self, member: str = "alice") -> int:
        return next(iter(self.state.members[member].roster))


def of_type[E: EffectBase](effects: Sequence[EffectBase], cls: type[E]) -> list[E]:
    return [e for e in effects if isinstance(e, cls)]


def one[E: EffectBase](effects: Sequence[EffectBase], cls: type[E]) -> E:
    found = of_type(effects, cls)
    assert len(found) == 1, f"attendu 1 {cls.__name__}, trouvé {len(found)} : {effects}"
    return found[0]
