"""Mise en pause d'un joueur dans sa run : ses parties ne comptent plus jusqu'à la reprise."""

from __future__ import annotations

from typing import Any

from tests.api.conftest import Login, user_id
from tests.api.test_runs_api import champions as champions  # fixture
from tests.api.test_runs_api import create_run, started_solo


def member(view: dict[str, Any], uid: object) -> dict[str, Any]:
    return next(m for m in view["members"] if m["user_id"] == str(uid))


async def test_member_pauses_and_resumes(login: Login, champions: list[int]) -> None:
    alice = await login("alice")
    run_id, _ = await started_solo(alice)

    paused = await alice.post(f"/api/runs/{run_id}/pause")
    assert paused.status_code == 200, paused.text
    assert member(paused.json(), user_id(alice))["paused_since"] is not None

    again = await alice.post(f"/api/runs/{run_id}/pause")
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_paused"

    resumed = await alice.post(f"/api/runs/{run_id}/resume")
    assert resumed.status_code == 200, resumed.text
    assert member(resumed.json(), user_id(alice))["paused_since"] is None

    again = await alice.post(f"/api/runs/{run_id}/resume")
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "not_paused"


async def test_pause_requires_a_started_run(login: Login, champions: list[int]) -> None:
    alice = await login("alice")
    run = await create_run(alice)
    response = await alice.post(f"/api/runs/{run['id']}/pause")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "run_inactive"


async def test_pause_is_visible_to_teammates_and_only_mine(
    login: Login, champions: list[int]
) -> None:
    alice, bob = await login("alice"), await login("bob")
    run = await create_run(alice, kind="team")
    code = (await alice.post(f"/api/runs/{run['id']}/invites", json={})).json()["code"]
    assert (await bob.post(f"/api/invites/{code}/join")).status_code == 200
    assert (await alice.post(f"/api/runs/{run['id']}/start")).status_code == 200

    assert (await bob.post(f"/api/runs/{run['id']}/pause")).status_code == 200

    view = (await alice.get(f"/api/runs/{run['id']}")).json()
    assert member(view, user_id(bob))["paused_since"] is not None
    assert member(view, user_id(alice))["paused_since"] is None
