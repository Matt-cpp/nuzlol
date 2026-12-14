"""Résolution d'une partie : drops, roue, mort, pénalités, fin de run, idempotence."""

from __future__ import annotations

import pytest

from nuzlol.engine import AlreadyProcessed, RuleViolation, RunKind
from nuzlol.engine.effects import (
    CapturesCancelled,
    ChampionAcquired,
    ChampionDied,
    DrawMade,
    GameRecorded,
    MemberEliminated,
    PenaltyApplied,
    RunEnded,
    WheelSkipped,
    WheelSpun,
)
from nuzlol.engine.rules.drops import DropsConfig, drop_chance
from nuzlol.engine.state import AcquisitionSource, DeathReason, RunStatus

from .harness import Harness, ScriptedRng, of_type, one, ruleset


def solo(**sections: dict[str, object]) -> Harness:
    """Run solo lancée. Avec le RNG scripté par défaut, le starter est le champion 40."""
    h = Harness(rules=ruleset(**sections) if sections else None)
    h.setup()
    assert h.starter() == 40
    return h


def to_capture_game(h: Harness, member: str = "alice") -> None:
    """Joue deux parties classiques gagnées : la suivante est une capture."""
    champion = h.state.members[member].alive[0]
    h.play(member, champion, win=True)
    h.play(member, champion, win=True)


# --- Mort ---------------------------------------------------------------------------------


def test_loss_kills_the_champion_played() -> None:
    h = solo()
    h.give("alice", 20)
    effects = h.play("alice", 20, win=False)
    died = one(effects, ChampionDied)
    assert (died.champion, died.reason) == (20, DeathReason.LOSS)
    assert 20 in h.dead()


def test_win_kills_nobody() -> None:
    h = solo()
    assert not of_type(h.play("alice", h.starter(), win=True), ChampionDied)


def test_dead_champion_cannot_be_played_again() -> None:
    h = solo()
    h.give("alice", 20)
    h.play("alice", 20, win=False)
    recorded = one(h.play("alice", 20, win=True), GameRecorded)
    assert (recorded.status, recorded.reason) == ("invalid", "champion_not_alive")


# --- Fin de run -----------------------------------------------------------------------------


def test_losing_the_last_champion_ends_a_solo_run() -> None:
    h = solo()
    effects = h.play("alice", h.starter(), win=False)
    assert one(effects, MemberEliminated).member_id == "alice"
    assert one(effects, RunEnded).reason == "all_members_eliminated"
    assert h.state.status is RunStatus.FINISHED


def test_games_after_the_end_are_ignored() -> None:
    h = solo()
    starter = h.starter()
    h.play("alice", starter, win=False)
    recorded = one(h.finish("alice", starter, win=True), GameRecorded)
    assert (recorded.status, recorded.reason) == ("ignored", "run_inactive")


def test_capture_on_the_last_game_keeps_the_run_alive() -> None:
    """Captures gardées : appliquées avant la mort, la run continue avec le champion capturé."""
    h = solo(loss={"keep_captures": True})
    to_capture_game(h)
    effects = h.play("alice", h.starter(), win=False, kills={30: 1})
    assert one(effects, WheelSpun).result == 30
    assert h.alive() == [30]
    assert not of_type(effects, RunEnded)


def test_team_run_ends_only_when_everyone_is_eliminated() -> None:
    h = Harness(kind=RunKind.TEAM)
    h.setup(members=("alice", "bob"))
    effects = h.play("alice", h.starter("alice"), win=False)
    assert one(effects, MemberEliminated).member_id == "alice"
    assert not of_type(effects, RunEnded)
    ignored = one(h.play("alice", 25, win=True), GameRecorded)
    assert ignored.reason == "member_eliminated"
    effects = h.play("bob", h.starter("bob"), win=False)
    assert one(effects, RunEnded)


# --- Drops ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("formula", "kills", "expected"),
    [
        ("linear", 0, 0.0),
        ("linear", 1, 0.05),
        ("linear", 3, 0.15),
        ("linear", 40, 1.0),
        ("compound", 1, 0.05),
        ("compound", 2, 1 - 0.95**2),
    ],
)
def test_drop_chance(formula: str, kills: int, expected: float) -> None:
    cfg = DropsConfig.model_validate({"formula": formula})
    assert drop_chance(cfg, kills) == pytest.approx(expected)


def test_drop_chance_is_capped() -> None:
    cfg = DropsConfig(chance_per_kill=0.3, max_chance=0.5)
    assert drop_chance(cfg, 3) == 0.5


def test_kills_on_a_champion_add_up_to_one_roll() -> None:
    h = solo()
    h.rng = ScriptedRng({"drop:": 0.14})  # < 3 × 5 %
    effects = h.play("alice", h.starter(), win=True, kills={30: 3})
    draw = one(effects, DrawMade)
    assert (draw.kind, draw.probability, draw.result) == ("drop", pytest.approx(0.15), [30])
    acquired = one(effects, ChampionAcquired)
    assert (acquired.champion, acquired.source) == (30, AcquisitionSource.DROP)
    assert one(effects, GameRecorded).captured == [30]


def test_failed_roll_gives_nothing() -> None:
    h = solo()
    h.rng = ScriptedRng({"drop:": 0.16})
    effects = h.play("alice", h.starter(), win=True, kills={30: 3})
    assert one(effects, DrawMade).result == []
    assert not of_type(effects, ChampionAcquired)


def test_owned_dead_and_unowned_champions_cannot_drop() -> None:
    h = solo()
    h.rng = ScriptedRng({"drop:": 0.0})
    h.give("alice", 20, 21)
    h.play("alice", 21, win=False)  # 21 meurt
    h.state.members["alice"].unowned = {22}
    effects = h.play("alice", 20, win=True, kills={20: 1, 21: 2, 22: 1, 23: 1})
    assert [a.champion for a in of_type(effects, ChampionAcquired)] == [23]
    assert [d.candidates for d in of_type(effects, DrawMade)] == [[23]]


def test_drops_also_happen_in_capture_games() -> None:
    h = solo()
    to_capture_game(h)
    h.rng = ScriptedRng({"drop:": 0.0, "wheel:": 0.0})
    effects = h.play("alice", h.starter(), win=True, kills={30: 1, 31: 1})
    sources = [(a.champion, a.source) for a in of_type(effects, ChampionAcquired)]
    # Les deux champions droppent : la roue n'a plus de candidat.
    assert sources == [(30, AcquisitionSource.DROP), (31, AcquisitionSource.DROP)]
    assert one(effects, WheelSkipped).reason == "no_eligible"


def test_drops_can_be_disabled_in_capture_games() -> None:
    h = solo(drops={"in_capture_games": False})
    to_capture_game(h)
    h.rng = ScriptedRng({"drop:": 0.0, "wheel:": 0.0})
    effects = h.play("alice", h.starter(), win=True, kills={30: 1})
    assert [a.source for a in of_type(effects, ChampionAcquired)] == [AcquisitionSource.WHEEL]


def test_max_drops_per_game() -> None:
    h = solo(drops={"max_per_game": 1})
    h.rng = ScriptedRng({"drop:": 0.0})
    effects = h.play("alice", h.starter(), win=True, kills={30: 1, 31: 1, 32: 1})
    assert [a.champion for a in of_type(effects, ChampionAcquired)] == [30]


def test_drops_disabled() -> None:
    h = solo(drops={"enabled": False})
    h.rng = ScriptedRng({"drop:": 0.0})
    assert not of_type(h.play("alice", h.starter(), win=True, kills={30: 5}), DrawMade)


# --- Roue -----------------------------------------------------------------------------------


def test_wheel_is_weighted_by_kills() -> None:
    h = solo()
    to_capture_game(h)
    # Candidats [30, 31] avec poids [1, 3] : 0.3 × 4 = 1.2 ≥ 1 → 31.
    h.rng = ScriptedRng({"wheel:": 0.3})
    effects = h.play("alice", h.starter(), win=True, kills={30: 1, 31: 3})
    spun = one(effects, WheelSpun)
    assert (spun.candidates, spun.weights, spun.result) == ([30, 31], [1.0, 3.0], 31)
    assert one(effects, GameRecorded).captured == [31]


def test_uniform_wheel() -> None:
    h = solo(wheel={"weighting": "uniform"})
    to_capture_game(h)
    h.rng = ScriptedRng({"wheel:": 0.3})  # 0.3 × 2 = 0.6 < 1 → 30
    spun = one(h.play("alice", h.starter(), win=True, kills={30: 1, 31: 3}), WheelSpun)
    assert (spun.weights, spun.result) == ([1.0, 1.0], 30)


def test_no_kill_means_no_wheel() -> None:
    h = solo()
    to_capture_game(h)
    effects = h.play("alice", h.starter(), win=True)
    assert one(effects, WheelSkipped).reason == "no_kills"
    assert not of_type(effects, WheelSpun)
    # La partie compte : on repart sur une partie classique.
    assert h.state.counters["team"] == 3


def test_wheel_excludes_owned_and_dead_champions() -> None:
    h = solo()
    h.give("alice", 20)
    to_capture_game(h)
    effects = h.play("alice", 20, win=True, kills={h.starter(): 1, 20: 2, 30: 1})
    spun = one(effects, WheelSpun)
    assert spun.candidates == [30]


def test_classic_game_has_no_wheel() -> None:
    h = solo()
    effects = h.play("alice", h.starter(), win=True, kills={30: 4})
    assert not of_type(effects, WheelSpun)
    assert not of_type(effects, WheelSkipped)


# --- Défaite : captures gardées ou annulées ---------------------------------------------------


def test_captures_kept_on_loss_when_configured() -> None:
    h = solo(loss={"keep_captures": True})
    h.give("alice", 20)
    to_capture_game(h)
    h.rng = ScriptedRng({"drop:": 0.0})
    effects = h.play("alice", 20, win=False, kills={30: 1, 31: 1})
    assert {a.champion for a in of_type(effects, ChampionAcquired)} == {30, 31}
    assert not of_type(effects, CapturesCancelled)


def test_captures_cancelled_on_loss_by_default() -> None:
    h = solo()
    h.give("alice", 20)
    to_capture_game(h)
    h.rng = ScriptedRng({"drop:": 0.0})
    effects = h.play("alice", 20, win=False, kills={30: 1})
    assert one(effects, CapturesCancelled).reason == "loss"
    assert not of_type(effects, ChampionAcquired)
    assert not of_type(effects, WheelSpun)
    assert not of_type(effects, DrawMade)
    assert 20 in h.dead()


def test_cancelled_captures_on_last_champion_end_the_run() -> None:
    h = solo()
    to_capture_game(h)
    effects = h.play("alice", h.starter(), win=False, kills={30: 1})
    assert one(effects, RunEnded)


# --- Champion hors roster ---------------------------------------------------------------------


def test_off_roster_game_is_invalid_without_penalty_by_default() -> None:
    h = solo()
    h.give("alice", 20)
    effects = h.play("alice", 33, win=False, kills={30: 5})
    recorded = one(effects, GameRecorded)
    assert (recorded.status, recorded.reason) == ("invalid", "champion_not_alive")
    assert not of_type(effects, ChampionDied)
    assert not of_type(effects, DrawMade)
    assert sorted(h.alive()) == sorted([h.starter(), 20])


def test_off_roster_penalty_kills_a_random_alive_champion() -> None:
    h = solo(off_roster={"kill_random_champion": True})
    h.give("alice", 20)
    h.rng = ScriptedRng({"penalty:": 0.0})
    effects = h.play("alice", 33, win=True)
    victim = min(h.starter(), 20)
    assert one(effects, PenaltyApplied).champion == victim
    died = one(effects, ChampionDied)
    assert (died.champion, died.reason) == (victim, DeathReason.PENALTY)


def test_off_roster_penalty_can_end_the_run() -> None:
    h = solo(off_roster={"kill_random_champion": True})
    effects = h.play("alice", 33, win=True)
    assert one(effects, RunEnded)


# --- Recevabilité, idempotence ----------------------------------------------------------------


def test_same_match_is_never_applied_twice() -> None:
    h = solo()
    h.give("alice", 20)
    match_id = h.new_match_id()
    h.finish("alice", 20, win=False, match_id=match_id)
    with pytest.raises(AlreadyProcessed):
        h.finish("alice", 20, win=False, match_id=match_id)


def test_repeated_detection_is_a_no_op() -> None:
    h = solo()
    match_id, _ = h.detect("alice", h.starter())
    _, effects = h.detect("alice", h.starter(), match_id=match_id)
    assert effects == []


def test_remake_changes_nothing() -> None:
    h = solo()
    effects = h.play("alice", h.starter(), win=False, remake=True, kills={30: 9})
    recorded = one(effects, GameRecorded)
    assert (recorded.status, recorded.reason) == ("ignored", "remake")
    assert not of_type(effects, ChampionDied)
    assert h.state.counters == {}


def test_game_before_starter_is_ignored() -> None:
    from nuzlol.engine.events import MemberJoined, RunStarted

    h = Harness()
    h.send(MemberJoined(member_id="alice"))
    h.send(RunStarted(champion_pool=list(range(1, 10))))
    _, detected = h.detect("alice", 1)
    assert detected == []
    recorded = one(h.finish("alice", 1, win=True), GameRecorded)
    assert recorded.reason == "no_starter"


def test_cancelling_an_unknown_game_is_refused() -> None:
    h = solo()
    with pytest.raises(RuleViolation) as exc:
        h.cancel("alice", "EUW1_999")
    assert exc.value.code == "not_pending"
