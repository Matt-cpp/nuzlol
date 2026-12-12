from __future__ import annotations

import pytest

from nuzlol.engine import Rng, RuleViolation, RunKind
from nuzlol.engine.effects import ChampionAcquired, StarterOffered
from nuzlol.engine.events import MemberJoined, RunStarted, StarterChosen, UnownedListUpdated
from nuzlol.engine.state import AcquisitionSource, RunStatus

from .harness import POOL, Harness, of_type, one, ruleset


def test_start_offers_pool_size_distinct_champions() -> None:
    h = Harness(rules=ruleset(starter={"pool_size": 5}), rng=Rng(bytes(32)))
    h.send(MemberJoined(member_id="alice"))
    effects = h.send(RunStarted(champion_pool=POOL))
    offer = one(effects, StarterOffered).champions
    assert len(offer) == len(set(offer)) == 5
    assert set(offer) <= set(POOL)
    assert h.state.status is RunStatus.ACTIVE


def test_offer_is_reproducible_from_seed() -> None:
    def offer(seed: bytes) -> list[int]:
        h = Harness(rng=Rng(seed))
        h.send(MemberJoined(member_id="alice"))
        return one(h.send(RunStarted(champion_pool=POOL)), StarterOffered).champions

    assert offer(b"a" * 32) == offer(b"a" * 32)
    assert offer(b"a" * 32) != offer(b"b" * 32)


def test_unowned_champions_are_never_offered() -> None:
    h = Harness(rng=Rng(bytes(32)))
    h.send(MemberJoined(member_id="alice", unowned=[1, 2, 3, 4]))
    offer = one(h.send(RunStarted(champion_pool=[1, 2, 3, 4, 5, 6])), StarterOffered).champions
    assert sorted(offer) == [5, 6]


def test_unowned_list_can_be_ignored_by_ruleset() -> None:
    h = Harness(rules=ruleset(unowned={"respect_list": False}), rng=Rng(bytes(32)))
    h.send(MemberJoined(member_id="alice", unowned=[1, 2]))
    offer = one(h.send(RunStarted(champion_pool=[1, 2])), StarterOffered).champions
    assert sorted(offer) == [1, 2]


def test_choosing_an_offered_champion_starts_the_roster() -> None:
    h = Harness()
    h.send(MemberJoined(member_id="alice"))
    h.send(RunStarted(champion_pool=POOL))
    offer = h.state.members["alice"].starter_offer
    assert offer
    effect = one(h.send(StarterChosen(member_id="alice", champion=offer[1])), ChampionAcquired)
    assert effect.source is AcquisitionSource.STARTER
    assert h.alive() == [offer[1]]
    assert h.state.members["alice"].starter_offer is None


def test_cannot_choose_a_champion_outside_the_offer() -> None:
    h = Harness()
    h.send(MemberJoined(member_id="alice"))
    h.send(RunStarted(champion_pool=POOL))
    offer = h.state.members["alice"].starter_offer or []
    outsider = next(c for c in POOL if c not in offer)
    with pytest.raises(RuleViolation) as exc:
        h.send(StarterChosen(member_id="alice", champion=outsider))
    assert exc.value.code == "starter_not_offered"


def test_cannot_choose_twice() -> None:
    h = Harness()
    h.setup()
    with pytest.raises(RuleViolation) as exc:
        h.send(StarterChosen(member_id="alice", champion=h.starter()))
    assert exc.value.code == "starter_already_chosen"


def test_cannot_choose_before_the_run_starts() -> None:
    h = Harness()
    h.send(MemberJoined(member_id="alice"))
    with pytest.raises(RuleViolation) as exc:
        h.send(StarterChosen(member_id="alice", champion=1))
    assert exc.value.code == "run_not_active"


def test_solo_run_accepts_a_single_member() -> None:
    h = Harness()
    h.send(MemberJoined(member_id="alice"))
    with pytest.raises(RuleViolation) as exc:
        h.send(MemberJoined(member_id="bob"))
    assert exc.value.code == "solo_run_full"


@pytest.mark.parametrize(
    ("already_set_up", "code"), [(False, "no_members"), (True, "already_started")]
)
def test_invalid_start(already_set_up: bool, code: str) -> None:
    h = Harness()
    if already_set_up:
        h.setup()
    with pytest.raises(RuleViolation) as exc:
        h.send(RunStarted(champion_pool=POOL))
    assert exc.value.code == code


def test_each_team_member_gets_an_offer_and_late_joiners_too() -> None:
    h = Harness(kind=RunKind.TEAM)
    h.send(MemberJoined(member_id="alice"))
    h.send(MemberJoined(member_id="bob"))
    effects = h.send(RunStarted(champion_pool=POOL))
    assert {e.member_id for e in of_type(effects, StarterOffered)} == {"alice", "bob"}
    late = h.send(MemberJoined(member_id="carol"))
    assert one(late, StarterOffered).member_id == "carol"


def test_unowned_list_update_applies_to_later_draws() -> None:
    h = Harness()
    h.setup()
    h.send(UnownedListUpdated(member_id="alice", champions=[7, 7, 3]))
    assert h.state.members["alice"].unowned == {3, 7}


def test_unknown_member_is_refused() -> None:
    h = Harness()
    h.setup()
    with pytest.raises(RuleViolation) as exc:
        h.send(UnownedListUpdated(member_id="mallory", champions=[]))
    assert exc.value.code == "unknown_member"
