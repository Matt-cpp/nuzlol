"""Accès aux fixtures : vraies parties EUW anonymisées (scripts/fetch_fixtures.py)."""

from __future__ import annotations

import copy
import json
from functools import cache
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures"


@cache
def _load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / name).read_text("utf-8"))
    return data


def index() -> dict[str, dict[str, str]]:
    data: dict[str, dict[str, str]] = json.loads((FIXTURES / "index.json").read_text("utf-8"))
    return data


def match(kind: str) -> dict[str, Any]:
    return copy.deepcopy(_load(f"{kind}.match.json"))


def timeline(kind: str) -> dict[str, Any]:
    return copy.deepcopy(_load(f"{kind}.timeline.json"))


def player(kind: str) -> str:
    return index()[kind]["player"]


def participant(kind: str, puuid: str | None = None) -> dict[str, Any]:
    target = puuid or player(kind)
    return next(p for p in match(kind)["info"]["participants"] if p["puuid"] == target)


KINDS = sorted(index())
