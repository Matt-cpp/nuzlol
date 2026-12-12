"""Lecture de vraies parties : les kills de la timeline doivent recouper les stats du match."""

from __future__ import annotations

from typing import Any

import pytest

from nuzlol.riot.parsing import MatchParseError, parse_player_game, trim_timeline
from tests.riot import fixtures_data as fx


@pytest.mark.parametrize("kind", fx.KINDS)
def test_parse_matches_the_match_summary(kind: str) -> None:
    match, timeline = fx.match(kind), fx.timeline(kind)
    me = fx.participant(kind)
    game = parse_player_game(match, timeline, fx.player(kind))
    assert game.match_id == fx.index()[kind]["match_id"]
    assert game.champion == me["championId"]
    assert game.win is me["win"]
    assert game.queue_id == match["info"]["queueId"]
    assert game.remake is False
    assert game.ended_at > game.started_at
    # Recoupement avec les statistiques officielles du match.
    assert sum(game.kills.values()) == me["kills"]


@pytest.mark.parametrize("kind", fx.KINDS)
def test_every_participant_parses_consistently(kind: str) -> None:
    """Pour les 10 joueurs : kills = stat officielle, et victimes toutes dans l'équipe adverse."""
    match, timeline = fx.match(kind), fx.timeline(kind)
    for p in match["info"]["participants"]:
        game = parse_player_game(match, timeline, p["puuid"])
        enemies = {
            q["championId"] for q in match["info"]["participants"] if q["teamId"] != p["teamId"]
        }
        assert sum(game.kills.values()) == p["kills"], p["championName"]
        assert set(game.kills) <= enemies


def test_fixture_kinds() -> None:
    assert {"ranked_win", "ranked_loss"} <= set(fx.KINDS)
    assert parse_player_game(fx.match("ranked_win"), fx.timeline("ranked_win"), fx.player(
        "ranked_win"
    )).win  # fmt: skip
    assert not parse_player_game(
        fx.match("ranked_loss"), fx.timeline("ranked_loss"), fx.player("ranked_loss")
    ).win


def test_remake_flag() -> None:
    """Aucun remake réel trouvé au niveau Challenger : copie d'un vrai match avec le drapeau
    officiel `gameEndedInEarlySurrender`, seule donnée lue pour détecter un remake."""
    match = fx.match("ranked_loss")
    for p in match["info"]["participants"]:
        p["gameEndedInEarlySurrender"] = True
    game = parse_player_game(match, fx.timeline("ranked_loss"), fx.player("ranked_loss"))
    assert game.remake is True


def test_to_event() -> None:
    game = parse_player_game(fx.match("ranked_win"), fx.timeline("ranked_win"), fx.player(
        "ranked_win"
    ))  # fmt: skip
    event = game.to_event("membre-1")
    assert (event.match_id, event.champion, event.win, event.kills) == (
        game.match_id,
        game.champion,
        True,
        game.kills,
    )


def test_unknown_player_is_an_error() -> None:
    with pytest.raises(MatchParseError):
        parse_player_game(fx.match("ranked_win"), fx.timeline("ranked_win"), "puuid-inconnu")


def test_trim_timeline_keeps_events() -> None:
    timeline: dict[str, Any] = {
        "info": {"frames": [{"participantFrames": {"1": {}}, "events": [{"type": "X"}]}]}
    }
    assert trim_timeline(timeline) == {"info": {"frames": [{"events": [{"type": "X"}]}]}}
