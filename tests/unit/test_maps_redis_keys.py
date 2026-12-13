"""STU-MAPS MAPS-1a D6 (task 6249): the keys of the map cap go through ``tenant_redis``.

Spec: ``project-docs/specs/ai_studio_rows/STU-MAPS.md``, MAPS-1a done-when 6. Each
case runs the limiter of the route (``gateway.routes.maps.take_call``) on a fake
client and reads each raw key that the client gets.

These cases sit beside ``test_tenant_redis.py`` and not in it. That file is a
scanner file over the budget of ``test_scanner_budget.py`` (CIV-33d), so a pull
request that edits it fails there.

Mutations run on 2026-12-13, each one turned a named case red:

* ``take_call`` counts under the org ``shared`` -> ``test_the_maps_cap_sends_only_keys_with_the_prefix_of_the_org``.
* ``take_call`` drops the org window -> ``test_the_maps_org_cap_key_has_the_prefix_of_its_org``.

STU-MAPS MAPS-2 D5 (task 6250) adds the keys of the road route: the cache, the cap of a member
and the count of the day. Mutation run on 2026-12-13: ``_cached`` builds its key under the org
``shared`` -> ``test_the_route_keys_have_the_prefix_of_the_org_and_no_coordinate``.
"""

from __future__ import annotations

from typing import Any

import pytest
from acb_common import tenant_redis as tr
from acb_common.tenant_redis import KEY_ROOT, TenantRedis

ORG_A = "org-aaaaaaaa"
ORG_B = "org-bbbbbbbb"


@pytest.fixture(autouse=True)
def _unbound():
    """Each case starts with NO tenant bound, as in ``test_tenant_redis.py``."""
    token = tr._ORGANIZATION_ID.set(None)
    try:
        yield
    finally:
        tr._ORGANIZATION_ID.reset(token)


async def test_the_maps_cap_sends_only_keys_with_the_prefix_of_the_org(monkeypatch) -> None:
    """STU-MAPS MAPS-1a D6 and done-when 6 (task 6249): the cap of the tile routes
    runs ``door_limiter.take`` through this wrapper. The case runs the limiter of
    the route on a fake client and reads each raw key that the client gets. Each
    key is ``cc:<org>:door-rl:maps:call:minute:...``, the two orgs never share a
    key, and no key holds the address of the member. Red when the route counts
    on a raw client, or with a key that has no org."""
    from gateway.routes import maps as maps_routes

    sent: list[str] = []

    class _Pipe:
        def __init__(self) -> None:
            self.ops: list[str] = []

        def incr(self, name: str, amount: int = 1) -> _Pipe:
            sent.append(name)
            self.ops.append("incr")
            return self

        def expireat(self, name: str, when: int) -> _Pipe:
            sent.append(name)
            self.ops.append("end")
            return self

        async def execute(self) -> list[Any]:
            return [1 if op == "incr" else True for op in self.ops]

    class _Client:
        def pipeline(self, transaction: bool = False) -> _Pipe:
            return _Pipe()

    monkeypatch.setattr(tr, "get_tenant_redis", lambda **_: TenantRedis(_Client()))
    assert await maps_routes.take_call(ORG_A, "ana@alpha.example") is None
    first = list(sent)
    sent.clear()
    assert await maps_routes.take_call(ORG_B, "ana@alpha.example") is None
    second = list(sent)
    assert first and second
    assert all(k.startswith(f"{KEY_ROOT}:{ORG_A}:door-rl:maps:") for k in first)
    assert all(k.startswith(f"{KEY_ROOT}:{ORG_B}:door-rl:maps:") for k in second)
    assert any(k.startswith(f"{KEY_ROOT}:{ORG_A}:door-rl:maps:call:minute:") for k in first)
    assert not set(first) & set(second)
    assert not any("ana@alpha.example" in k for k in first + second)


async def test_the_maps_org_cap_key_has_the_prefix_of_its_org(monkeypatch) -> None:
    """STU-MAPS MAPS-1a D6, fix round 1 (PR 4561): the cap of one org counts in
    ``cc:<org>:door-rl:maps:org:minute:<bucket>:all``. Two members of one org
    share that key, and another org never does. Red when the org cap counts on a
    key with no org, or when the route drops the org cap."""
    from gateway.routes import maps as maps_routes

    sent: list[str] = []

    class _Pipe:
        def __init__(self) -> None:
            self.ops: list[str] = []

        def incr(self, name: str, amount: int = 1) -> _Pipe:
            sent.append(name)
            self.ops.append("incr")
            return self

        def expireat(self, name: str, when: int) -> _Pipe:
            self.ops.append("end")
            return self

        async def execute(self) -> list[Any]:
            return [1 if op == "incr" else True for op in self.ops]

    class _Client:
        def pipeline(self, transaction: bool = False) -> _Pipe:
            return _Pipe()

    from acb_common import door_limiter

    monkeypatch.setattr(tr, "get_tenant_redis", lambda **_: TenantRedis(_Client()))
    # One fixed time, so the three calls fall in one window of a minute.
    monkeypatch.setattr(door_limiter.time, "time", lambda: 1_800_000_030.0)
    for org, member in ((ORG_A, "ana@alpha.example"), (ORG_A, "ben@alpha.example"), (ORG_B, "ana@alpha.example")):
        assert await maps_routes.take_call(org, member) is None
    org_keys = [k for k in sent if ":door-rl:maps:org:" in k]
    assert len(org_keys) == 3
    a_keys = {k for k in org_keys if k.startswith(f"{KEY_ROOT}:{ORG_A}:door-rl:maps:org:minute:")}
    b_keys = {k for k in org_keys if k.startswith(f"{KEY_ROOT}:{ORG_B}:door-rl:maps:org:minute:")}
    assert len(a_keys) == 1 and len(b_keys) == 1, "the two members of one org share one key"
    assert all(k.endswith(":all") for k in org_keys)


async def test_the_route_keys_have_the_prefix_of_the_org_and_no_coordinate(monkeypatch) -> None:
    """STU-MAPS MAPS-2 D5 and done-when 4 (task 6250): the road route runs three Redis keys
    through this wrapper: the cache (``maps-route``), the cap of the member (``door-rl:maps:route``)
    and the count of the day (``maps:lookups``). The case runs the route on a fake client, with a
    fake of the outside call, and reads each raw key. Each key has the prefix of its org, the two
    orgs share none, and no key holds a coordinate or the address of the member."""
    import json

    import httpx
    from acb_auth import UserContext, UserRole, build_access, get_current_user
    from acb_common import get_settings
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway import outbound_guard
    from gateway.maps import line as route_line
    from gateway.routes import maps as maps_routes

    sent: list[str] = []
    store: dict[str, Any] = {}

    class _Pipe:
        def __init__(self) -> None:
            self.ops: list[tuple[str, str]] = []

        def incr(self, name: str, amount: int = 1) -> _Pipe:
            sent.append(name)
            self.ops.append(("incr", name))
            return self

        def expireat(self, name: str, when: int) -> _Pipe:
            sent.append(name)
            self.ops.append(("end", name))
            return self

        async def execute(self) -> list[Any]:
            out: list[Any] = []
            for op, name in self.ops:
                if op == "incr":
                    store[name] = int(store.get(name, 0)) + 1
                    out.append(store[name])
                else:
                    out.append(True)
            return out

    class _Client:
        def pipeline(self, transaction: bool = False) -> _Pipe:
            return _Pipe()

        async def get(self, name: str) -> Any:
            sent.append(name)
            return store.get(name)

        async def setex(self, name: str, seconds: int, value: Any) -> Any:
            sent.append(name)
            store[name] = value
            return True

        async def decrby(self, name: str, amount: int = 1) -> Any:
            sent.append(name)
            return 0

    line = route_line.encode([(77.606543, 12.975601), (77.584777, 12.950743)])
    body = {"routes": [{"summary": {"distance": 4300, "duration": 600}, "segments": [], "geometry": line}]}

    async def wire(method: str, url: str, **kw: Any) -> outbound_guard.Answer:
        return outbound_guard.Answer(status_code=200, body=json.dumps(body).encode(), headers=httpx.Headers())

    import acb_audit
    from gateway.maps import openrouteservice as ors

    ors.key_guard().reset()
    monkeypatch.setattr(acb_audit, "record", lambda _event: None)
    monkeypatch.setattr(tr, "get_tenant_redis", lambda **_: TenantRedis(_Client()))
    monkeypatch.setattr(outbound_guard, "request_https", wire)
    s = get_settings()
    monkeypatch.setattr(s, "maps_route_orgs", "*", raising=False)
    monkeypatch.setattr(s, "maps_orgs", "*", raising=False)
    monkeypatch.setattr(s, "maps_ors_api_key", "k", raising=False)

    def keys_of(org: str) -> list[str]:
        sent.clear()
        app = FastAPI()
        app.include_router(maps_routes.router)
        app.dependency_overrides[get_current_user] = lambda: UserContext(
            email="ana@alpha.example", role=UserRole.EMPLOYEE, organization_id=org,
            access=build_access([], roles=["member"]))
        res = TestClient(app).post("/maps/route", json={"points": [
            {"lat": 12.975601, "lng": 77.606543}, {"lat": 12.950743, "lng": 77.584777}]})
        assert res.status_code == 200, res.text
        return list(sent)

    first = keys_of(ORG_A)
    second = keys_of(ORG_B)
    for keys, org in ((first, ORG_A), (second, ORG_B)):
        assert keys and all(k.startswith(f"{KEY_ROOT}:{org}:") for k in keys), keys
        assert any(k.startswith(f"{KEY_ROOT}:{org}:maps-route:") for k in keys)
        assert any(k.startswith(f"{KEY_ROOT}:{org}:door-rl:maps:route:minute:") for k in keys)
        assert any(k.startswith(f"{KEY_ROOT}:{org}:maps:lookups:") for k in keys)
    assert not set(first) & set(second)
    joined = " ".join(first + second)
    for text in ("12.97", "77.60", "ana@alpha.example"):
        assert text not in joined
