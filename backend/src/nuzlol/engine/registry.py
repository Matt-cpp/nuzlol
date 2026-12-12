"""Registre des règles.

Une règle est une classe de `nuzlol.engine.rules` (un fichier par règle) qui déclare :

- `key` : le nom de sa section dans le ruleset ;
- `config_model` : le modèle pydantic de cette section, valeurs par défaut comprises
  (ou `None` si la règle n'a rien de configurable) ;
- ses handlers, marqués par `@on(TypeEvenement, Phase.X)`.

Les modules du paquet `rules` sont découverts automatiquement. Ajouter une règle revient donc
à ajouter **un fichier** : le ruleset, son JSON Schema (et donc l'éditeur du front) et le
pipeline de traitement en tiennent compte sans autre modification.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass
from enum import IntEnum
from functools import cache
from typing import TYPE_CHECKING, Any, ClassVar, TypeVar

from pydantic import BaseModel

from nuzlol.engine.events import EventBase

if TYPE_CHECKING:
    from nuzlol.engine.context import Context


class Phase(IntEnum):
    """Ordre de traitement d'un événement. Dans une même phase, `order` départage."""

    VALIDATE = 10  # l'événement est-il recevable ? (file, remake, idempotence…)
    ASSIGN = 20  # type de partie, propositions de starters…
    CHECK = 30  # champion joué conforme au roster ?
    COUNT = 40  # avance du compteur de parties
    CAPTURE = 50  # drops, roue
    DEATH = 60  # mort du champion joué
    RECORD = 80  # récapitulatif (exécuté même si la partie a été écartée)
    END = 90  # élimination, fin de run (exécuté même si la partie a été écartée)


ALWAYS_RUN_FROM = Phase.RECORD

E = TypeVar("E", bound=EventBase)

_HANDLER_ATTR = "__nuzlol_handlers__"


def on[E: EventBase](
    event_type: type[E], phase: Phase, order: int = 0
) -> Callable[[Callable[[Any, Context, E], None]], Callable[[Any, Context, E], None]]:
    """Déclare une méthode de règle comme handler d'un type d'événement."""

    def decorator(fn: Callable[[Any, Context, E], None]) -> Callable[[Any, Context, E], None]:
        specs: list[tuple[type[EventBase], Phase, int]] = getattr(fn, _HANDLER_ATTR, [])
        specs.append((event_type, phase, order))
        setattr(fn, _HANDLER_ATTR, specs)
        return fn

    return decorator


class Rule:
    key: ClassVar[str]
    title: ClassVar[str] = ""
    config_model: ClassVar[type[BaseModel] | None] = None


@dataclass(frozen=True)
class Handler:
    rule: Rule
    event_type: type[EventBase]
    phase: Phase
    order: int
    fn: Callable[[Context, Any], None]

    @property
    def name(self) -> str:
        return f"{self.rule.key}.{getattr(self.fn, '__name__', '?')}"


@dataclass(frozen=True)
class Registry:
    rules: tuple[Rule, ...]
    handlers: tuple[Handler, ...]

    def handlers_for(self, event_type: type[EventBase]) -> list[Handler]:
        return [h for h in self.handlers if issubclass(event_type, h.event_type)]

    def config_sections(self) -> dict[str, type[BaseModel]]:
        return {r.key: r.config_model for r in self.rules if r.config_model is not None}

    def key_for_config(self, model: type[BaseModel]) -> str:
        for rule in self.rules:
            if rule.config_model is model:
                return rule.key
        raise KeyError(f"Aucune règle ne déclare la configuration {model.__name__}")


def _discover_rule_classes() -> list[type[Rule]]:
    package = importlib.import_module("nuzlol.engine.rules")
    classes: list[type[Rule]] = []
    for info in sorted(pkgutil.iter_modules(package.__path__), key=lambda m: m.name):
        module = importlib.import_module(f"{package.__name__}.{info.name}")
        for _, obj in inspect.getmembers(module, inspect.isclass):
            if issubclass(obj, Rule) and obj is not Rule and obj.__module__ == module.__name__:
                classes.append(obj)
    return classes


def build_registry(rule_classes: list[type[Rule]]) -> Registry:
    rules: list[Rule] = []
    handlers: list[Handler] = []
    seen_keys: set[str] = set()
    for cls in rule_classes:
        if cls.key in seen_keys:
            raise ValueError(f"Deux règles utilisent la clé '{cls.key}'")
        seen_keys.add(cls.key)
        rule = cls()
        rules.append(rule)
        for _, method in inspect.getmembers(cls, inspect.isfunction):
            for event_type, phase, order in getattr(method, _HANDLER_ATTR, []):
                bound = getattr(rule, method.__name__)
                handlers.append(Handler(rule, event_type, phase, order, bound))
    handlers.sort(key=lambda h: (h.phase, h.order, h.rule.key))
    return Registry(rules=tuple(rules), handlers=tuple(handlers))


@cache
def get_registry() -> Registry:
    return build_registry(_discover_rule_classes())
