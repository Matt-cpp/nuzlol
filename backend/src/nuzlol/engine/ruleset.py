"""Ruleset : configuration déclarative et validée d'une run.

Le modèle complet est assemblé à partir des sections déclarées par chaque règle (voir
`registry`). Au lancement d'une run, le ruleset est sérialisé (`to_dict`) et figé dans la run.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any, Literal, TypeVar, cast

import yaml
from pydantic import BaseModel, ConfigDict, Field, create_model

from nuzlol.engine.registry import get_registry

SCHEMA_VERSION = 1
T = TypeVar("T", bound=BaseModel)


class RulesetHeader(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = SCHEMA_VERSION
    name: str = Field(default="Nuzlocke classique", min_length=1, max_length=80)
    description: str = Field(default="", max_length=2000)


@cache
def ruleset_model() -> type[BaseModel]:
    sections: dict[str, Any] = {
        key: (model, Field(default_factory=model))
        for key, model in get_registry().config_sections().items()
    }
    return create_model(
        "Ruleset",
        __base__=RulesetHeader,
        __doc__="Règles d'une run Nuzlocke LoL",
        **sections,
    )


class Ruleset:
    """Ruleset validé. Accès typé à une section : `ruleset.section(DropsConfig)`."""

    def __init__(self, model: BaseModel) -> None:
        self._model = model

    @classmethod
    def default(cls) -> Ruleset:
        return cls(ruleset_model()())

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Ruleset:
        return cls(ruleset_model().model_validate(data))

    @classmethod
    def from_yaml(cls, text: str) -> Ruleset:
        data: object = yaml.safe_load(text) or {}
        if not isinstance(data, dict):
            raise ValueError("Le ruleset YAML doit être un objet")
        return cls.from_dict(cast(dict[str, Any], data))

    @classmethod
    def from_file(cls, path: Path) -> Ruleset:
        return cls.from_yaml(path.read_text(encoding="utf-8"))

    @property
    def name(self) -> str:
        return cast(RulesetHeader, self._model).name

    def section(self, model: type[T]) -> T:
        value = getattr(self._model, get_registry().key_for_config(model))
        if not isinstance(value, model):
            raise TypeError(f"Section {model.__name__} invalide")
        return value

    def to_dict(self) -> dict[str, Any]:
        return self._model.model_dump(mode="json")

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Ruleset) and self.to_dict() == other.to_dict()

    def __repr__(self) -> str:
        return f"Ruleset({self.to_dict()!r})"

    def __hash__(self) -> int:
        return hash(repr(self.to_dict()))


def ruleset_json_schema() -> dict[str, Any]:
    """JSON Schema du ruleset : sert à l'éditeur du front et aux éditeurs YAML."""
    schema = ruleset_model().model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    return schema
