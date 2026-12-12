"""Pureté, rejeu, vérification des tirages et invariants sur des runs aléatoires."""

from __future__ import annotations

import json

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from nuzlol.engine import Rng, RunKind, RunState, process, replay
from nuzlol.engine.effects import EFFECT_ADAPTER, ChampionAcquired, DrawMade, GameRecorded
from nuzlol.engine.events import (
    GameFinished,
    MemberJoined,
    RunStarted,
    StarterChosen,
    parse_event,
)
from nuzlol.engine.state import AcquisitionSource, ChampionStatus, RunStatus
from nuzlol.engine.verify import verify_draw

from .harness import Harness, ruleset

SEED = b"graine-de-test-suffisamment-longue"


def busy_run(seed: bytes = SEED) -> Harness:
    """Une run solo avec du hasard réel : starters, drops, roue."""
    h = Harness(rules=ruleset(drops={"chance_per_kill": 0.1}), rng=Rng(seed))
    h.setup()
    for i in range(30):
        alive = h.alive()
        if not alive:
            break
        kills = {(i * 7) % 39 + 1: 1 + i % 3, (i * 11) % 39 + 1: 1, (i * 13) % 39 + 1: 2}
        h.play("alice", alive[i % len(alive)], win=i % 4 != 3, kills=kills)
    return h


def test_process_does_not_mutate_its_input() -> None:
    state = RunState.new("r", RunKind.SOLO)
    before = state.model_dump()
    process(state, MemberJoined(member_id="alice"), ruleset(), Rng(SEED))
    assert state.model_dump() == before


def test_replay_rebuilds_the_same_state_and_effects() -> None:
    h = busy_run()
    state, outcomes = replay(RunState.new("run-1", RunKind.SOLO), h.log, h.rules, Rng(SEED))
    assert state == h.state
    assert [e for o in outcomes for e in o.effects] == h.effects


def test_replay_from_stored_json() -> None:
    """Le journal survit à un aller-retour JSON (stockage en base)."""
    h = busy_run()
    stored = [json.loads(e.model_dump_json()) for e in h.log]
    events = [parse_event(d) for d in stored]
    state, _ = replay(RunState.new("run-1", RunKind.SOLO), events, h.rules, Rng(SEED))
    assert state == h.state
    effects = [EFFECT_ADAPTER.validate_json(e.model_dump_json()) for e in h.effects]
    assert effects == h.effects


def test_all_draws_are_verifiable_once_the_seed_is_revealed() -> None:
    h = busy_run()
    draws = [e for e in h.effects if isinstance(e, DrawMade)]
    assert {d.kind for d in draws} >= {"starter", "drop", "wheel"}
    assert all(verify_draw(Rng(SEED), d) for d in draws)
    assert not any(verify_draw(Rng(b"une-autre-graine-tout-aussi-longue"), d) for d in draws)


def test_tampered_draw_is_detected() -> None:
    h = busy_run()
    drop = next(e for e in h.effects if isinstance(e, DrawMade) and e.kind == "drop")
    forged = drop.model_copy(update={"result": [] if drop.result else drop.candidates})
    assert not verify_draw(Rng(SEED), forged)


games = st.lists(
    st.tuples(
        st.integers(0, 9),  # index du champion joué (dans le roster vivant, ou hors roster)
        st.booleans(),  # victoire
        st.booleans(),  # remake
        st.dictionaries(st.integers(1, 45), st.integers(0, 4), max_size=4),  # kills
    ),
    max_size=40,
)


@settings(max_examples=150, suppress_health_check=[HealthCheck.too_slow], deadline=None)
@given(games, st.binary(min_size=16, max_size=32), st.integers(1, 4))
def test_invariants_on_random_runs(
    plays: list[tuple[int, bool, bool, dict[int, int]]], seed: bytes, every: int
) -> None:
    rules = ruleset(game_type={"capture_every": every}, drops={"chance_per_kill": 0.3})
    h = Harness(rules=rules, rng=Rng(seed))
    h.send(MemberJoined(member_id="alice"))
    h.send(RunStarted(champion_pool=list(range(1, 41))))
    offer = h.state.members["alice"].starter_offer
    assert offer
    h.send(StarterChosen(member_id="alice", champion=offer[0]))

    ever_dead: set[int] = set()
    for index, win, remake, kills in plays:
        member = h.state.members["alice"]
        alive = member.alive
        champion = alive[index % len(alive)] if alive and index < 8 else 41 + index
        effects = h.finish("alice", champion, win=win, remake=remake, kills=kills)
        member = h.state.members["alice"]

        # Un champion mort ne revit jamais et n'est jamais recapturé.
        dead_now = set(member.dead)
        assert ever_dead <= dead_now
        ever_dead = dead_now
        # Les captures ne viennent que de champions tués pendant la partie.
        for acquired in (e for e in effects if isinstance(e, ChampionAcquired)):
            assert acquired.source in (AcquisitionSource.DROP, AcquisitionSource.WHEEL)
            assert kills.get(acquired.champion, 0) > 0
        # Chaque partie produit exactement un récapitulatif.
        assert sum(isinstance(e, GameRecorded) for e in effects) == 1
        # La run est terminée si et seulement si il ne reste aucun champion vivant.
        assert (h.state.status is RunStatus.FINISHED) == (not member.alive)
        assert all(
            e.status in (ChampionStatus.ALIVE, ChampionStatus.DEAD) for e in member.roster.values()
        )

    valid = sum(1 for e in h.effects if isinstance(e, GameRecorded) and e.status == "valid")
    assert h.state.counters.get("team", 0) == valid
    # Chaque match n'est résolu qu'une fois.
    with_ids = [e.match_id for e in h.effects if isinstance(e, GameRecorded)]
    assert len(with_ids) == len(set(with_ids))
    assert all(isinstance(e, GameFinished) for e in h.log[3:])
