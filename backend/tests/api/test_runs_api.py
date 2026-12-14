from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from nuzlol.db.models import Champion
from tests.api.conftest import Login, user_id


@pytest.fixture
async def champions(sessions: async_sessionmaker[AsyncSession]) -> list[int]:
    keys = list(range(1, 31))
    async with sessions.begin() as s:
        for key in keys:
            s.add(Champion(key=key, slug=f"c{key}", name=f"Champion {key}", image="x.png",
                           ddragon_version="15.1.1"))  # fmt: skip
    return keys


async def create_run(client: httpx.AsyncClient, **body: Any) -> dict[str, Any]:
    response = await client.post("/api/runs", json={"name": "Ma run", **body})
    assert response.status_code == 201, response.text
    return response.json()


async def started_solo(client: httpx.AsyncClient, **body: Any) -> tuple[str, int]:
    run = await create_run(client, **body)
    view = (await client.post(f"/api/runs/{run['id']}/start")).json()
    offer = view["members"][0]["starter_offer"]
    chosen = await client.post(f"/api/runs/{run['id']}/starter", json={"champion": offer[0]})
    assert chosen.status_code == 200, chosen.text
    return run["id"], offer[0]


async def test_create_and_view_a_run(login: Login, champions: list[int]) -> None:
    alice = await login("alice")
    summary = await create_run(alice, kind="solo")
    assert summary["status"] == "lobby" and summary["role"] == "owner"
    assert summary["is_active"] is True  # première run : devient la run active
    view = (await alice.get(f"/api/runs/{summary['id']}")).json()
    assert view["ruleset"]["game_type"]["capture_every"] == 3
    assert view["seed"] is None and len(view["seed_commitment"]) == 64
    assert [m["display_name"] for m in view["members"]] == ["alice"]
    assert len((await alice.get("/api/runs")).json()) == 1


async def test_custom_ruleset_is_validated_and_frozen(login: Login) -> None:
    alice = await login("alice")
    bad = await alice.post("/api/runs", json={"name": "x", "ruleset": {"drops": {"oops": 1}}})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "invalid_ruleset"
    run = await create_run(alice, ruleset={"game_type": {"capture_every": 5}})
    view = (await alice.get(f"/api/runs/{run['id']}")).json()
    assert view["ruleset"]["game_type"]["capture_every"] == 5


async def test_start_choose_starter_and_next_game(login: Login, champions: list[int]) -> None:
    alice = await login("alice")
    run_id, starter = await started_solo(alice)
    view = (await alice.get(f"/api/runs/{run_id}")).json()
    me = view["members"][0]
    assert view["status"] == "active"
    assert me["alive"] == [starter] and me["starter_offer"] is None
    assert me["next_game"] == {
        "ordinal": 1,
        "game_type": "classic",
        "games_until_capture": 2,
        "current": None,
    }
    again = await alice.post(f"/api/runs/{run_id}/starter", json={"champion": starter})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "starter_already_chosen"


async def test_start_without_champions_is_refused(login: Login) -> None:
    alice = await login("alice")
    run = await create_run(alice)
    response = await alice.post(f"/api/runs/{run['id']}/start")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "empty_pool"


async def test_invitation_flow(login: Login, champions: list[int]) -> None:
    alice, bob, carol = await login("alice"), await login("bob"), await login("carol")
    run = await create_run(alice, kind="team")
    invite = (await alice.post(f"/api/runs/{run['id']}/invites", json={"max_uses": 1})).json()
    code = invite["code"]

    preview = (await bob.get(f"/api/invites/{code}")).json()
    assert (preview["run_name"], preview["member_count"]) == ("Ma run", 1)
    joined = await bob.post(f"/api/invites/{code}/join")
    assert joined.status_code == 200 and joined.json()["role"] == "member"
    assert joined.json()["is_active"] is True

    used = await carol.post(f"/api/invites/{code}/join")
    assert used.status_code == 410
    assert used.json()["error"]["code"] == "invite_used_up"

    view = (await bob.get(f"/api/runs/{run['id']}")).json()
    assert view["my_role"] == "member"
    assert sorted(m["display_name"] for m in view["members"]) == ["alice", "bob"]
    listed = (await alice.get(f"/api/runs/{run['id']}/invites")).json()
    assert listed[0]["uses"] == 1 and "code" not in listed[0]


async def test_revoked_and_unknown_invites(login: Login) -> None:
    alice, bob = await login("alice"), await login("bob")
    run = await create_run(alice, kind="team")
    invite = (await alice.post(f"/api/runs/{run['id']}/invites", json={})).json()
    revoked = await alice.delete(f"/api/runs/{run['id']}/invites/{invite['id']}")
    assert revoked.status_code == 204
    assert (await bob.post(f"/api/invites/{invite['code']}/join")).status_code == 404
    assert (await bob.get("/api/invites/inconnu")).status_code == 404


async def test_cannot_join_twice_or_join_a_full_solo_run(login: Login) -> None:
    alice, bob = await login("alice"), await login("bob")
    solo = await create_run(alice, kind="solo")
    code = (await alice.post(f"/api/runs/{solo['id']}/invites", json={})).json()["code"]
    full = await bob.post(f"/api/invites/{code}/join")
    assert full.status_code == 409
    assert full.json()["error"]["code"] == "solo_run_full"
    assert (await alice.post(f"/api/invites/{code}/join")).json()["error"]["code"] == (
        "already_member"
    )
    # L'échec n'a pas consommé d'utilisation.
    listed = (await alice.get(f"/api/runs/{solo['id']}/invites")).json()
    assert listed[0]["uses"] == 0


async def test_manual_game_history_and_correction(login: Login, champions: list[int]) -> None:
    alice = await login("alice")
    # Sans drop : la défaite corrigée doit tuer le seul champion (pas de capture aléatoire).
    run_id, starter = await started_solo(alice, ruleset={"drops": {"enabled": False}})
    manual = await alice.post(
        f"/api/runs/{run_id}/manual-games",
        json={
            "member_id": str(user_id(alice)),
            "champion": starter,
            "win": True,
            "kills": {"25": 2},
            "match_id": "EUW1_42",
            "reason": "Worker en panne",
        },
    )
    assert manual.status_code == 201, manual.text

    games = (await alice.get(f"/api/runs/{run_id}/games")).json()
    assert [(g["match_id"], g["win"], g["manual"], g["kills"]) for g in games] == [
        ("EUW1_42", True, True, {"25": 2})
    ]
    feed = (await alice.get(f"/api/runs/{run_id}/feed")).json()
    assert "game_recorded" in [e["type"] for e in feed]
    events = (await alice.get(f"/api/runs/{run_id}/events")).json()
    game_event = next(e for e in events if e["type"] == "game_finished")
    assert game_event["reason"] == "Worker en panne"

    corrected = {**game_event["payload"], "win": False}
    preview = (
        await alice.post(
            f"/api/runs/{run_id}/corrections/preview",
            json={"target_seq": game_event["seq"], "payload": corrected},
        )
    ).json()
    assert preview["has_changes"] and preview["status_after"] == "finished"

    applied = await alice.post(
        f"/api/runs/{run_id}/corrections",
        json={"target_seq": game_event["seq"], "payload": corrected, "reason": "Défaite"},
    )
    assert applied.status_code == 200
    view = (await alice.get(f"/api/runs/{run_id}")).json()
    assert view["status"] == "finished"
    assert view["seed"] is not None  # graine révélée en fin de run
    events = (await alice.get(f"/api/runs/{run_id}/events")).json()
    fixed = next(e for e in events if e["seq"] == game_event["seq"])
    assert fixed["corrected"] and fixed["original_payload"]["win"] is True


async def test_manual_game_for_a_non_member_is_refused(login: Login, champions: list[int]) -> None:
    alice = await login("alice")
    run_id, starter = await started_solo(alice)
    response = await alice.post(
        f"/api/runs/{run_id}/manual-games",
        json={"member_id": str(uuid.uuid4()), "champion": starter, "win": True, "reason": "x"},
    )
    assert response.status_code == 404


async def test_profile_unowned_list_and_active_run(login: Login, champions: list[int]) -> None:
    alice, bob = await login("alice"), await login("bob")
    run_id, _ = await started_solo(alice)
    other = await create_run(alice, kind="team")
    assert (await alice.put("/api/me/unowned", json={"champions": [5, 3, 5]})).json() == [3, 5]
    me = (await alice.get("/api/me")).json()
    assert me["user"]["unowned_champions"] == [3, 5]

    switched = await alice.put("/api/me/active-run", json={"run_id": other["id"]})
    assert switched.json()["active_run_id"] == other["id"]
    actives = [r["id"] for r in (await alice.get("/api/me")).json()["runs"] if r["is_active"]]
    assert actives == [other["id"]]
    assert (await bob.put("/api/me/active-run", json={"run_id": run_id})).status_code == 404
    assert (await alice.put("/api/me/active-run", json={"run_id": None})).status_code == 200


async def test_owner_deletes_a_run_with_its_history(login: Login, champions: list[int]) -> None:
    alice, bob = await login("alice"), await login("bob")
    run_id, starter = await started_solo(alice, kind="team")
    code = (await alice.post(f"/api/runs/{run_id}/invites", json={})).json()["code"]
    assert (await bob.post(f"/api/invites/{code}/join")).json()["is_active"] is True
    game = {"member_id": str(user_id(alice)), "champion": starter, "queue_id": 420, "win": True,
            "reason": "test"}  # fmt: skip
    assert (await alice.post(f"/api/runs/{run_id}/manual-games", json=game)).status_code == 201

    assert (await bob.delete(f"/api/runs/{run_id}")).status_code == 403
    assert (await alice.delete(f"/api/runs/{run_id}")).status_code == 204
    assert (await alice.get(f"/api/runs/{run_id}")).status_code == 404
    for client in (alice, bob):
        me = (await client.get("/api/me")).json()
        assert me["runs"] == [] and me["user"]["active_run_id"] is None


async def test_public_metadata(login: Login, champions: list[int]) -> None:
    client = await login("alice")
    assert (await client.get("/api/health")).json() == {"status": "ok"}
    assert len((await client.get("/api/champions")).json()) == len(champions)
    schema = (await client.get("/api/rulesets/schema")).json()
    assert "game_type" in schema["properties"]
    assert (await client.get("/api/rulesets/default")).json()["name"] == "Nuzlocke classique"


async def test_in_game_status_and_auth_config(
    login: Login, champions: list[int], sessions: async_sessionmaker[AsyncSession]
) -> None:
    from nuzlol.db.base import utcnow
    from nuzlol.db.models import LiveGame, RiotAccount

    alice = await login("alice")
    run_id, starter = await started_solo(alice)
    view = (await alice.get(f"/api/runs/{run_id}")).json()
    assert view["members"][0]["in_game"] is False
    async with sessions.begin() as s:
        account = RiotAccount(user_id=user_id(alice), puuid="p-live", game_name="A",
                              tag_line="EUW", platform="euw1", verified_at=utcnow())  # fmt: skip
        s.add(account)
        await s.flush()
        s.add(LiveGame(riot_account_id=account.id, match_id="EUW1_9", run_id=uuid.UUID(run_id),
                       champion_key=starter, queue_id=420))  # fmt: skip
    view = (await alice.get(f"/api/runs/{run_id}")).json()
    assert view["members"][0]["in_game"] is True
    config = (await alice.get("/api/auth/config")).json()
    assert config == {"discord": True, "dev_login": True}


async def test_live_stream_requires_redis(login: Login) -> None:
    alice = await login("alice")
    run = await create_run(alice)
    response = await alice.get(f"/api/runs/{run['id']}/live")
    assert response.status_code == 503  # pas de Redis dans le conteneur de test
