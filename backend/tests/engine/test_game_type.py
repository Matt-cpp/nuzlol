"""Compteur de parties et type de partie (classique / capture)."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from nuzlol.engine import RunKind, next_game
from nuzlol.engine.effects import GameCounted, GameRecorded, GameTypeDetermined
from nuzlol.engine.rules.game_type import (
    GameTypeConfig,
    games_until_capture,
    is_capture,
)
from nuzlol.engine.state import GameType

from .harness import ARAM, Harness, of_type, one, ruleset


def captures(cfg: GameTypeConfig, upto: int = 12) -> list[int]:
    return [n for n in range(1, upto + 1) if is_capture(cfg, n)]


@pytest.mark.parametrize(
    ("every", "first", "expected"),
    [
        (3, None, [3, 6, 9, 12]),
        (3, 1, [1, 4, 7, 10]),
        (3, 2, [2, 5, 8, 11]),
        (1, None, list(range(1, 13))),
        (5, None, [5, 10]),
        (4, 10, [10]),
    ],
)
def test_capture_schedule(every: int, first: int | None, expected: list[int]) -> None:
    cfg = GameTypeConfig(capture_every=every, first_capture_at=first)
    assert captures(cfg) == expected


@given(st.integers(1, 10), st.one_of(st.none(), st.integers(1, 20)), st.integers(1, 200))
def test_games_until_capture_points_to_next_capture(
    every: int, first: int | None, ordinal: int
) -> None:
    cfg = GameTypeConfig(capture_every=every, first_capture_at=first)
    k = games_until_capture(cfg, ordinal)
    assert is_capture(cfg, ordinal + k)
    assert not any(is_capture(cfg, ordinal + j) for j in range(k))


def ordinals_and_types(h: Harness, champion: int, results: list[str]) -> list[tuple[int, str]]:
    """Joue une suite de parties ('W', 'L', 'R' remake, 'Q' file non comptée)."""
    out: list[tuple[int, str]] = []
    for r in results:
        effects = h.play(
            "alice",
            champion,
            win=r != "L",
            remake=r == "R",
            queue=ARAM if r == "Q" else 420,
        )
        determined = of_type(effects, GameTypeDetermined)
        if determined:
            out.append((determined[0].ordinal, determined[0].game_type.value))
    return out


def test_every_third_valid_game_is_a_capture() -> None:
    h = Harness()
    h.setup()
    played = ordinals_and_types(h, h.starter(), ["W"] * 6)
    assert played == [
        (1, "classic"), (2, "classic"), (3, "capture"),
        (4, "classic"), (5, "classic"), (6, "capture"),
    ]  # fmt: skip


def test_remake_does_not_advance_the_counter() -> None:
    h = Harness()
    h.setup()
    played = ordinals_and_types(h, h.starter(), ["W", "W", "R", "W"])
    # La partie de capture n°3 tombe sur un remake : la suivante est à nouveau la n°3.
    assert played == [(1, "classic"), (2, "classic"), (3, "capture"), (3, "capture")]
    assert h.state.counters["team"] == 3


def test_queue_not_counted_is_ignored_from_detection() -> None:
    h = Harness()
    h.setup()
    played = ordinals_and_types(h, h.starter(), ["W", "Q", "W"])
    assert played == [(1, "classic"), (2, "classic")]
    recorded = of_type(h.effects, GameRecorded)
    assert [r.reason for r in recorded] == [None, "queue_not_counted", None]


def test_invalid_game_does_not_count() -> None:
    h = Harness()
    h.setup()
    starter = h.starter()
    outsider = 40 if starter != 40 else 39
    h.play("alice", starter, win=True)
    effects = h.play("alice", outsider, win=True)
    assert one(effects, GameRecorded).status == "invalid"
    assert not of_type(effects, GameCounted)
    assert next_game(h.state, h.rules, "alice").ordinal == 2


def test_type_is_frozen_at_detection() -> None:
    h = Harness()
    h.setup()
    starter = h.starter()
    h.play("alice", starter, win=True)
    h.play("alice", starter, win=True)
    match_id, effects = h.detect("alice", starter)
    assert one(effects, GameTypeDetermined).game_type is GameType.CAPTURE
    assert h.state.members["alice"].pending[match_id].game_type is GameType.CAPTURE
    recorded = one(h.finish("alice", starter, win=True, match_id=match_id), GameRecorded)
    assert (recorded.game_type, recorded.ordinal, recorded.live) == (GameType.CAPTURE, 3, True)


def test_game_missed_by_spectator_gets_its_type_at_finish() -> None:
    h = Harness()
    h.setup()
    effects = h.finish("alice", h.starter(), win=True)
    determined = one(effects, GameTypeDetermined)
    assert (determined.ordinal, determined.live) == (1, False)
    assert one(effects, GameRecorded).live is False


def test_next_game_while_previous_is_unprocessed() -> None:
    """Une partie terminée mais pas encore traitée est supposée valide."""
    h = Harness()
    h.setup()
    starter = h.starter()
    first, _ = h.detect("alice", starter)
    second, effects = h.detect("alice", starter)
    assert one(effects, GameTypeDetermined).ordinal == 2
    h.finish("alice", starter, win=True, match_id=first)
    h.finish("alice", starter, win=True, match_id=second)
    assert h.state.counters["team"] == 2


def test_cancelled_game_frees_its_slot() -> None:
    h = Harness()
    h.setup()
    starter = h.starter()
    match_id, _ = h.detect("alice", starter)
    effects = h.cancel("alice", match_id)
    assert one(effects, GameRecorded).status == "cancelled"
    assert h.state.members["alice"].pending == {}
    assert next_game(h.state, h.rules, "alice").ordinal == 1


def test_off_roster_game_in_progress_does_not_move_the_countdown() -> None:
    h = Harness()
    h.setup()
    starter = h.starter()
    outsider = 40 if starter != 40 else 39
    before = next_game(h.state, h.rules, "alice")
    h.detect("alice", outsider)  # hors roster, en attente
    after = next_game(h.state, h.rules, "alice")
    assert (after.ordinal, after.games_until_capture) == (
        before.ordinal,
        before.games_until_capture,
    )


def test_off_roster_pending_game_does_not_take_a_rank() -> None:
    """Partie hors roster pas encore traitée, puis partie valide : la seconde garde son rang."""
    h = Harness()
    h.setup()
    starter = h.starter()
    outsider = 40 if starter != 40 else 39
    off_roster, _ = h.detect("alice", outsider)
    valid, effects = h.detect("alice", starter)
    assert one(effects, GameTypeDetermined).ordinal == 1
    h.finish("alice", outsider, win=True, match_id=off_roster)
    h.finish("alice", starter, win=True, match_id=valid)
    assert h.state.counters["team"] == 1


def test_next_game_info() -> None:
    h = Harness()
    h.setup()
    starter = h.starter()
    info = next_game(h.state, h.rules, "alice")
    assert (info.ordinal, info.game_type, info.games_until_capture) == (1, GameType.CLASSIC, 2)
    h.play("alice", starter, win=True)
    h.play("alice", starter, win=True)
    info = next_game(h.state, h.rules, "alice")
    assert (info.game_type, info.games_until_capture, info.current) == (GameType.CAPTURE, 0, None)
    match_id, _ = h.detect("alice", starter)
    info = next_game(h.state, h.rules, "alice")
    assert info.current is not None
    assert info.current.match_id == match_id
    assert (info.ordinal, info.games_until_capture) == (4, 2)


def test_first_capture_offset() -> None:
    h = Harness(rules=ruleset(game_type={"first_capture_at": 1}))
    h.setup()
    played = ordinals_and_types(h, h.starter(), ["W"] * 4)
    assert [t for _, t in played] == ["capture", "classic", "classic", "capture"]


# --- Runs d'équipe -------------------------------------------------------------------------


def team(scope: str = "team") -> Harness:
    h = Harness(kind=RunKind.TEAM, rules=ruleset(game_type={"counter_scope": scope}))
    h.setup(members=("alice", "bob"))
    return h


def test_team_members_playing_together_share_the_capture_game() -> None:
    h = team()
    a, b = h.starter("alice"), h.starter("bob")
    for _ in range(2):
        match_id = h.new_match_id()  # même match pour les deux joueurs
        h.detect("alice", a, match_id=match_id)
        h.detect("bob", b, match_id=match_id)
        h.finish("alice", a, win=True, match_id=match_id)
        h.finish("bob", b, win=True, match_id=match_id)
    assert h.state.counters["team"] == 2
    match_id = h.new_match_id()
    _, ea = h.detect("alice", a, match_id=match_id)
    _, eb = h.detect("bob", b, match_id=match_id)
    assert one(ea, GameTypeDetermined).game_type is GameType.CAPTURE
    assert one(eb, GameTypeDetermined).game_type is GameType.CAPTURE


def test_team_games_detected_at_the_same_counter_share_the_ordinal() -> None:
    h = team()
    a, b = h.starter("alice"), h.starter("bob")
    ma, ea = h.detect("alice", a)
    mb, eb = h.detect("bob", b)  # match différent, en parallèle
    assert one(ea, GameTypeDetermined).ordinal == one(eb, GameTypeDetermined).ordinal == 1
    h.finish("alice", a, win=True, match_id=ma)
    h.finish("bob", b, win=True, match_id=mb)
    assert h.state.counters["team"] == 1


def test_team_counter_advances_when_anyone_plays() -> None:
    h = team()
    h.play("alice", h.starter("alice"), win=True)
    h.play("alice", h.starter("alice"), win=True)
    assert next_game(h.state, h.rules, "bob").game_type is GameType.CAPTURE


def test_player_scope_keeps_separate_counters() -> None:
    h = team("player")
    h.play("alice", h.starter("alice"), win=True)
    h.play("alice", h.starter("alice"), win=True)
    assert next_game(h.state, h.rules, "alice").game_type is GameType.CAPTURE
    assert next_game(h.state, h.rules, "bob").ordinal == 1
    assert h.state.counters == {"alice": 2}


@given(st.lists(st.sampled_from("WRQI"), max_size=40), st.integers(1, 6))
def test_counter_equals_number_of_valid_games(results: list[str], every: int) -> None:
    """Propriété : seules les parties valides comptent, et les captures tombent pile."""
    h = Harness(rules=ruleset(game_type={"capture_every": every}))
    h.setup()
    starter = h.starter()
    valid_types: list[GameType] = []
    for r in results:
        champion = starter if r != "I" else (40 if starter != 40 else 39)
        effects = h.play(
            "alice", champion, win=True, remake=r == "R", queue=ARAM if r == "Q" else 420
        )
        recorded = one(effects, GameRecorded)
        if recorded.status == "valid":
            assert recorded.game_type is not None
            valid_types.append(recorded.game_type)
    assert h.state.counters.get("team", 0) == len(valid_types) == results.count("W")
    expected = [GameType.CAPTURE if n % every == 0 else GameType.CLASSIC
                for n in range(1, len(valid_types) + 1)]  # fmt: skip
    assert valid_types == expected
