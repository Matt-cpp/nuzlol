"""Rulesets enregistrés, statistiques, records et relance d'une run."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.db.models import Champion
from tests.api.conftest import Login, UserClient, user_id


@pytest.fixture
async def champions(sessions: async_sessionmaker[AsyncSession]) -> list[int]:
    keys = list(range(1, 31))
    async with sessions.begin() as s:
        for key in keys:
            s.add(Champion(key=key, slug=f"c{key}", name=f"C{key}", image="x.png",
                           ddragon_version="15.1.1"))  # fmt: skip
    return keys


# --- Rulesets -------------------------------------------------------------------------------------


async def test_ruleset_crud(login: Login) -> None:
    alice = await login("alice")
    created = await alice.post(
        "/api/rulesets",
        json={"name": "Hardcore", "config": {"loss": {"keep_captures": False}}},
    )
    assert created.status_code == 201, created.text
    ruleset = created.json()
    assert ruleset["config"]["name"] == "Hardcore"
    assert ruleset["config"]["loss"]["keep_captures"] is False
    assert ruleset["config"]["drops"]["chance_per_kill"] == 0.05  # valeurs par défaut complétées

    updated = await alice.put(
        f"/api/rulesets/{ruleset['id']}",
        json={"name": "Hardcore+", "config": {**ruleset["config"], "starter": {"pool_size": 1}}},
    )
    assert updated.json()["config"]["starter"]["pool_size"] == 1
    assert updated.json()["config"]["name"] == "Hardcore+"
    assert [r["name"] for r in (await alice.get("/api/rulesets")).json()] == ["Hardcore+"]
    assert (await alice.delete(f"/api/rulesets/{ruleset['id']}")).status_code == 204
    assert (await alice.get("/api/rulesets")).json() == []


async def test_invalid_ruleset_explains_the_problem(login: Login) -> None:
    alice = await login("alice")
    response = await alice.post(
        "/api/rulesets", json={"name": "x", "config": {"drops": {"chance_per_kill": 2}}}
    )
    assert response.status_code == 422
    assert "drops.chance_per_kill" in response.json()["error"]["message"]


async def test_rulesets_are_private(login: Login) -> None:
    alice, mallory = await login("alice"), await login("mallory")
    ruleset = (await alice.post("/api/rulesets", json={"name": "Secret"})).json()
    url = f"/api/rulesets/{ruleset['id']}"
    assert (await mallory.get(url)).status_code == 404
    assert (await mallory.put(url, json={"name": "volé"})).status_code == 404
    assert (await mallory.delete(url)).status_code == 404
    assert (await mallory.get("/api/rulesets")).json() == []
    run = await mallory.post("/api/runs", json={"name": "r", "ruleset_id": ruleset["id"]})
    assert run.status_code == 404


async def test_run_from_saved_ruleset_is_frozen(login: Login) -> None:
    alice = await login("alice")
    ruleset = (
        await alice.post(
            "/api/rulesets", json={"name": "Rapide", "config": {"game_type": {"capture_every": 2}}}
        )
    ).json()
    run = (await alice.post("/api/runs", json={"name": "r", "ruleset_id": ruleset["id"]})).json()
    await alice.put(
        f"/api/rulesets/{ruleset['id']}",
        json={"name": "Rapide", "config": {"game_type": {"capture_every": 9}}},
    )
    view = (await alice.get(f"/api/runs/{run['id']}")).json()
    assert view["ruleset"]["game_type"]["capture_every"] == 2
    assert view["ruleset"]["name"] == "Rapide"


async def test_ruleset_and_ruleset_id_are_exclusive(login: Login) -> None:
    alice = await login("alice")
    ruleset = (await alice.post("/api/rulesets", json={"name": "A"})).json()
    response = await alice.post(
        "/api/runs", json={"name": "r", "ruleset": {}, "ruleset_id": ruleset["id"]}
    )
    assert response.json()["error"]["code"] == "ambiguous_ruleset"


# --- Statistiques et relance -------------------------------------------------------------------


async def solo_started(client: UserClient, **body: Any) -> tuple[str, int]:
    run = (await client.post("/api/runs", json={"name": "Stats", **body})).json()
    view = (await client.post(f"/api/runs/{run['id']}/start")).json()
    starter = view["members"][0]["starter_offer"][0]
    await client.post(f"/api/runs/{run['id']}/starter", json={"champion": starter})
    return run["id"], starter


async def manual(
    client: UserClient, run_id: str, champion: int, win: bool, kills: dict[str, int]
) -> httpx.Response:
    response = await client.post(
        f"/api/runs/{run_id}/manual-games",
        json={
            "member_id": str(user_id(client)),
            "champion": champion,
            "win": win,
            "kills": kills,
            "reason": "test",
        },
    )
    assert response.status_code == 201, response.text
    return response


async def test_run_stats_per_champion(login: Login, champions: list[int]) -> None:
    alice = await login("alice")
    # Roue garantie : une partie de capture dès la 2e partie, sans drop.
    run_id, starter = await solo_started(
        alice,
        ruleset={"game_type": {"capture_every": 2}, "drops": {"enabled": False}},
    )
    other = next(c for c in champions if c != starter)
    await manual(alice, run_id, starter, True, {str(other): 2})
    await manual(alice, run_id, starter, True, {str(other): 1})  # capture : la roue donne `other`
    await manual(alice, run_id, other, False, {})  # `other` meurt

    (stats,) = (await alice.get(f"/api/runs/{run_id}/stats")).json()
    assert (stats["games"], stats["wins"], stats["losses"], stats["kills"]) == (3, 2, 1, 3)
    assert (stats["captures"], stats["deaths"]) == (1, 1)
    by_champ = {c["champion"]: c for c in stats["champions"]}
    first = by_champ[starter]
    assert (first["games"], first["wins"], first["kills"], first["captures"]) == (2, 2, 3, 1)
    assert (first["status"], first["source"], first["lifetime_games"]) == ("alive", "starter", 3)
    caught = by_champ[other]
    assert (caught["source"], caught["status"], caught["games"], caught["losses"]) == (
        "wheel",
        "dead",
        1,
        1,
    )
    assert caught["lifetime_games"] == 1


async def test_restart_a_finished_run(login: Login, champions: list[int]) -> None:
    alice, bob = await login("alice"), await login("bob")
    run = (await alice.post("/api/runs", json={"name": "Équipe", "kind": "team"})).json()
    code = (await alice.post(f"/api/runs/{run['id']}/invites", json={})).json()["code"]
    await bob.post(f"/api/invites/{code}/join")
    early = await alice.post(f"/api/runs/{run['id']}/restart")
    assert early.json()["error"]["code"] == "run_not_finished"

    view = (await alice.post(f"/api/runs/{run['id']}/start")).json()
    for client in (alice, bob):
        me = next(m for m in view["members"] if m["user_id"] == str(user_id(client)))
        await client.post(
            f"/api/runs/{run['id']}/starter", json={"champion": me["starter_offer"][0]}
        )
    view = (await alice.get(f"/api/runs/{run['id']}")).json()
    for member in view["members"]:  # tout le monde perd son starter : fin de run
        await alice.post(
            f"/api/runs/{run['id']}/manual-games",
            json={
                "member_id": member["user_id"],
                "champion": member["alive"][0],
                "win": False,
                "reason": "test",
            },
        )
    assert (await alice.get(f"/api/runs/{run['id']}")).json()["status"] == "finished"

    restarted = await alice.post(f"/api/runs/{run['id']}/restart")
    assert restarted.status_code == 201, restarted.text
    new = restarted.json()
    assert (new["status"], new["member_count"], new["name"]) == ("lobby", 2, "Équipe")
    new_view = (await bob.get(f"/api/runs/{new['id']}")).json()
    assert new_view["previous_run_id"] == run["id"]
    assert all(m["alive"] == [] for m in new_view["members"])
    assert (await bob.get("/api/me")).json()["user"]["active_run_id"] == new["id"]
    again = await alice.post(f"/api/runs/{run['id']}/restart")
    assert again.json()["error"]["code"] == "already_restarted"


async def test_records(login: Login, champions: list[int]) -> None:
    alice = await login("alice")
    run_id, starter = await solo_started(alice, ruleset={"drops": {"enabled": False}})
    await manual(alice, run_id, starter, True, {"5": 1})
    await manual(alice, run_id, starter, False, {})
    records = (await alice.get("/api/me/records")).json()
    (run,) = records["runs"]
    assert (run["games"], run["wins"], run["deaths"], run["status"]) == (2, 1, 1, "finished")
    assert records["longest_run"] == run_id
    assert records["most_captures"] is None
    assert records["champions"] == [{"champion": starter, "games": 2, "wins": 1, "kills": 1}]
