"""Événements d'entrée du moteur.

Un événement décrit un fait : un joueur a choisi un starter, le worker a détecté une partie,
une partie s'est terminée… Le moteur n'en reçoit jamais d'autres. Les événements sont stockés
tels quels dans le journal de la run (`run_events`), et rejouer ce journal reconstruit
exactement le même état.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

ChampionKey = Annotated[int, Field(ge=1, description="Clé numérique Data Dragon du champion")]


class EventBase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RunStarted(EventBase):
    """L'owner lance la run : le pool de champions disponible est figé à cet instant."""

    type: Literal["run_started"] = "run_started"
    champion_pool: list[ChampionKey]


class MemberJoined(EventBase):
    type: Literal["member_joined"] = "member_joined"
    member_id: str
    unowned: list[ChampionKey] = Field(default_factory=list[int])


class StarterChosen(EventBase):
    type: Literal["starter_chosen"] = "starter_chosen"
    member_id: str
    champion: ChampionKey


class UnownedListUpdated(EventBase):
    """Le joueur a modifié la liste des champions qu'il ne possède pas en jeu (profil)."""

    type: Literal["unowned_list_updated"] = "unowned_list_updated"
    member_id: str
    champions: list[ChampionKey]


class GameEventBase(EventBase):
    member_id: str
    match_id: str = Field(description="Identifiant match-v5, ex. EUW1_7123456789")


class GameDetected(GameEventBase):
    """Le worker voit le joueur en partie (spectator-v5). Le type de partie est figé ici."""

    type: Literal["game_detected"] = "game_detected"
    champion: ChampionKey
    queue_id: int


class GameFinished(GameEventBase):
    """Résultat d'une partie, déduit de match-v5 et de sa timeline (ou saisi à la main).

    `kills` : champion ennemi → nombre de fois où le joueur l'a tué (killerId == joueur).
    """

    type: Literal["game_finished"] = "game_finished"
    champion: ChampionKey
    queue_id: int
    win: bool
    remake: bool = False
    kills: dict[ChampionKey, Annotated[int, Field(ge=0)]] = Field(default_factory=dict[int, int])
    manual: bool = False


class GameCancelled(GameEventBase):
    """Partie détectée mais jamais retrouvée dans match-v5 (abandon, délai dépassé…)."""

    type: Literal["game_cancelled"] = "game_cancelled"
    reason: str


Event = Annotated[
    RunStarted
    | MemberJoined
    | StarterChosen
    | UnownedListUpdated
    | GameDetected
    | GameFinished
    | GameCancelled,
    Field(discriminator="type"),
]

EVENT_ADAPTER: TypeAdapter[Event] = TypeAdapter(Event)


def parse_event(data: object) -> Event:
    """Désérialise un événement stocké (dict JSON) vers sa classe."""
    return EVENT_ADAPTER.validate_python(data)
