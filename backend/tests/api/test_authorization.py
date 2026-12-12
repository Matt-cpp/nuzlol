"""Contrôle d'accès : un non-membre ne peut ni lire ni modifier une run.

Les routes testées sont découvertes automatiquement : une nouvelle route `{run_id}` sans
garde fait échouer `test_every_run_route_requires_membership`, et elle est aussitôt couverte
par les tests paramétrés ci-dessous.
"""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

from nuzlol.api.app import create_app
from nuzlol.api.deps import require_member, require_owner
from tests.api.conftest import ORIGIN, Login


def _route_contexts(app: FastAPI) -> list[tuple[str, str, APIRoute]]:
    try:
        from fastapi.routing import iter_route_contexts  # FastAPI récent : routeurs paresseux

        contexts = [(c.path or "", c.route) for c in iter_route_contexts(app.routes)]
    except ImportError:  # pragma: no cover - anciennes versions
        contexts = [(r.path, r) for r in app.routes if isinstance(r, APIRoute)]
    routes: list[tuple[str, str, APIRoute]] = []
    for path, route in contexts:
        if isinstance(route, APIRoute):
            for method in sorted(route.methods or ()):
                routes.append((method, path, route))
    return routes


def _calls(dependant: Dependant) -> set[Any]:
    found: set[Any] = set()
    for dep in dependant.dependencies:
        found.add(dep.call)
        found |= _calls(dep)
    return found


ROUTES = _route_contexts(create_app())
RUN_ROUTES = [(m, p, r) for m, p, r in ROUTES if "{run_id}" in p]
OWNER_ROUTES = [(m, p) for m, p, r in RUN_ROUTES if require_owner in _calls(r.dependant)]


def test_route_discovery_found_the_run_routes() -> None:
    assert len(RUN_ROUTES) >= 10
    assert ("GET", "/api/runs/{run_id}") in [(m, p) for m, p, _ in RUN_ROUTES]


@pytest.mark.parametrize(("method", "path", "route"), RUN_ROUTES, ids=lambda v: str(v))
def test_every_run_route_requires_membership(method: str, path: str, route: APIRoute) -> None:
    assert require_member in _calls(route.dependant), f"{method} {path} n'exige pas d'être membre"


def _url(path: str, run_id: uuid.UUID) -> str:
    return path.replace("{run_id}", str(run_id)).replace("{invite_id}", str(uuid.uuid4()))


async def _create_run(client: httpx.AsyncClient) -> uuid.UUID:
    response = await client.post("/api/runs", json={"name": "Privée", "kind": "team"})
    assert response.status_code == 201, response.text
    return uuid.UUID(response.json()["id"])


@pytest.mark.parametrize(("method", "path"), [(m, p) for m, p, _ in RUN_ROUTES])
async def test_non_member_gets_404_everywhere(login: Login, method: str, path: str) -> None:
    owner = await login("owner")
    outsider = await login("mallory")
    run_id = await _create_run(owner)
    response = await outsider.request(method, _url(path, run_id), json={})
    assert response.status_code == 404, f"{method} {path} → {response.status_code}"
    assert response.json()["error"]["code"] == "run_not_found"


@pytest.mark.parametrize(("method", "path"), [(m, p) for m, p, _ in RUN_ROUTES])
async def test_anonymous_gets_401_everywhere(
    login: Login, anonymous: httpx.AsyncClient, method: str, path: str
) -> None:
    run_id = await _create_run(await login("owner"))
    response = await anonymous.request(method, _url(path, run_id), json={})
    assert response.status_code == 401


@pytest.mark.parametrize(("method", "path"), OWNER_ROUTES)
async def test_plain_member_cannot_use_owner_routes(login: Login, method: str, path: str) -> None:
    owner = await login("owner")
    member = await login("bob")
    run_id = await _create_run(owner)
    code = (await owner.post(f"/api/runs/{run_id}/invites", json={})).json()["code"]
    assert (await member.post(f"/api/invites/{code}/join")).status_code == 200
    response = await member.request(method, _url(path, run_id), json={})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "owner_only"


def test_owner_routes_are_the_expected_ones() -> None:
    assert ("POST", "/api/runs/{run_id}/start") in OWNER_ROUTES
    assert ("POST", "/api/runs/{run_id}/corrections") in OWNER_ROUTES
    assert ("POST", "/api/runs/{run_id}/starter") not in OWNER_ROUTES


async def test_unknown_run_and_foreign_run_are_indistinguishable(login: Login) -> None:
    owner, outsider = await login("owner"), await login("mallory")
    run_id = await _create_run(owner)
    foreign = await outsider.get(f"/api/runs/{run_id}")
    unknown = await outsider.get(f"/api/runs/{uuid.uuid4()}")
    assert foreign.status_code == unknown.status_code == 404
    assert foreign.json() == unknown.json()


async def test_runs_list_only_shows_own_runs(login: Login) -> None:
    owner, outsider = await login("owner"), await login("mallory")
    await _create_run(owner)
    assert (await outsider.get("/api/runs")).json() == []


@pytest.mark.parametrize("origin", [None, "https://evil.example"])
async def test_state_changing_requests_need_our_origin(login: Login, origin: str | None) -> None:
    client = await login("owner")
    headers = {"Origin": origin} if origin else {}
    if origin is None:
        del client.headers["Origin"]
    response = await client.post("/api/runs", json={"name": "x"}, headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "bad_origin"
    client.headers["Origin"] = ORIGIN
    assert (await client.post("/api/runs", json={"name": "x"})).status_code == 201


async def test_member_of_another_run_cannot_correct_this_one(login: Login) -> None:
    alice, bob = await login("alice"), await login("bob")
    alice_run = await _create_run(alice)
    await _create_run(bob)
    response = await bob.post(
        f"/api/runs/{alice_run}/corrections",
        json={"target_seq": 1, "payload": None, "reason": "triche"},
    )
    assert response.status_code == 404
