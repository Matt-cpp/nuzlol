"""Lecture d'un Riot ID tel que le joueur le colle (souvent copié depuis le client du jeu)."""

from __future__ import annotations

import pytest

from nuzlol.domain.accounts import AccountError, parse_riot_id


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Maître Yi#EUW", ("Maître Yi", "EUW")),
        ("  Maître Yi  #  EUW ", ("Maître Yi", "EUW")),
        # Le client encadre le nom et le tag de caractères d'isolation bidirectionnelle
        # invisibles (U+2066 … U+2069) quand on copie un Riot ID.
        ("⁦Smurf⁩#⁦EUW⁩", ("Smurf", "EUW")),
        ("⁨Mon Smurf⁩ #EUW1​", ("Mon Smurf", "EUW1")),
        ("﻿Smurf#EUW", ("Smurf", "EUW")),
        # Tags non latins : on en trouve dans les parties EUW.
        ("twtv Twilon#끝까지간다", ("twtv Twilon", "끝까지간다")),
        ("Mαster Oogwαy#ΕΛ1", ("Mαster Oogwαy", "ΕΛ1")),
        # Dièse et espace « pleine chasse » (claviers asiatiques), espace insécable.
        ("Smurf＃EUW", ("Smurf", "EUW")),
        ("Mon Smurf#EUW", ("Mon Smurf", "EUW")),
        # Nom de 16 caractères, le maximum autorisé par Riot.
        ("Abcdefghijklmnop#EUW", ("Abcdefghijklmnop", "EUW")),
    ],
)
def test_riot_ids_copied_from_the_game_are_accepted(raw: str, expected: tuple[str, str]) -> None:
    assert parse_riot_id(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["sans-tag", "#EUW", "Nom#", "Nom#E", "Nom#TROPLONG", "Nom#E U", "A#B#C", "Nom#EU_W", ""],
)
def test_malformed_riot_ids_are_refused(raw: str) -> None:
    with pytest.raises(AccountError) as error:
        parse_riot_id(raw)
    assert error.value.code == "invalid_riot_id"
