from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict, ValidationError

from nuzlol.engine import Ruleset
from nuzlol.engine.context import Context
from nuzlol.engine.events import GameFinished
from nuzlol.engine.registry import (
    Phase,
    Rule,
    _discover_rule_classes,
    build_registry,
    get_registry,
    on,
)
from nuzlol.engine.rules.drops import DropsConfig
from nuzlol.engine.rules.game_type import GameTypeConfig
from nuzlol.engine.schema import render

RULESETS = Path(__file__).resolve().parents[3] / "rulesets"


def test_default_yaml_matches_model_defaults() -> None:
    """Le fichier fourni doit rester aligné sur les valeurs par défaut du code."""
    from_file = Ruleset.from_file(RULESETS / "default.yaml").to_dict()
    defaults = Ruleset.default().to_dict()
    from_file.pop("description")
    defaults.pop("description")
    assert from_file == defaults


def test_committed_json_schema_is_up_to_date() -> None:
    committed = (RULESETS / "ruleset.schema.json").read_text(encoding="utf-8")
    assert json.loads(committed) == json.loads(render()), (
        "Schéma obsolète : lancer `python -m nuzlol.engine.schema ../rulesets/ruleset.schema.json`"
    )


def test_partial_ruleset_gets_defaults() -> None:
    rules = Ruleset.from_dict({"game_type": {"capture_every": 5}})
    assert rules.section(GameTypeConfig).capture_every == 5
    assert rules.section(GameTypeConfig).counter_scope == "team"
    assert rules.section(DropsConfig).chance_per_kill == 0.05


@pytest.mark.parametrize(
    "data",
    [
        {"unknown_section": {}},
        {"drops": {"chance_per_kil": 0.1}},
        {"drops": {"chance_per_kill": 1.5}},
        {"game_type": {"capture_every": 0}},
        {"game_type": {"counter_scope": "guild"}},
        {"starter": {"pool_size": 0}},
        {"queues": {"allowed": []}},
        {"schema_version": 2},
        {"wheel": {"weighting": "random"}},
    ],
)
def test_invalid_rulesets_are_rejected(data: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Ruleset.from_dict(data)


def test_yaml_must_be_an_object() -> None:
    with pytest.raises(ValueError, match="objet"):
        Ruleset.from_yaml("- 1\n- 2\n")


def test_round_trip_through_frozen_snapshot() -> None:
    rules = Ruleset.from_dict({"name": "Hardcore", "loss": {"keep_captures": False}})
    assert Ruleset.from_dict(json.loads(json.dumps(rules.to_dict()))) == rules


def test_every_configurable_rule_has_a_schema_section() -> None:
    schema = json.loads(render())
    for rule in get_registry().rules:
        if rule.config_model is not None:
            assert rule.key in schema["properties"]


def test_adding_a_rule_is_a_single_class() -> None:
    """Une nouvelle règle (config + comportement) suffit à étendre ruleset et pipeline."""

    class FirstBloodConfig(BaseModel):
        model_config = ConfigDict(extra="forbid")
        bonus: int = 1

    class FirstBlood(Rule):
        key = "first_blood"
        config_model = FirstBloodConfig

        @on(GameFinished, Phase.CAPTURE, order=99)
        def bonus(self, ctx: Context, event: GameFinished) -> None:
            pass

    registry = build_registry([*_discover_rule_classes(), FirstBlood])
    assert registry.config_sections()["first_blood"] is FirstBloodConfig
    assert any(h.name == "first_blood.bonus" for h in registry.handlers_for(GameFinished))


def test_duplicate_rule_keys_are_refused() -> None:
    class A(Rule):
        key = "same"

    class B(Rule):
        key = "same"

    with pytest.raises(ValueError, match="same"):
        build_registry([A, B])
