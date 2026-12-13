"""STU-MAPS MAPS-CAP (task 6292) — the ceiling of the map routes for the whole gateway process.

Code: ``apps/services/gateway/gateway/maps/process_cap.py`` and ``take_call`` in
``gateway/routes/maps.py``. The member cap and the org cap run on a stub of
``door_limiter.take``, so no Redis is needed (CI has none).

Mutations run on 2026-12-13, each one turned a named case red:

* ``take`` never refuses (``_count > CEILING`` -> ``False``) -> ``test_past_the_ceiling_the_route_answers_429_with_a_wait``.
* ``take_call`` drops the ``Retry-After`` of the ceiling -> the same case.
* ``take_call`` calls the ceiling BEFORE the member and org caps ->
  ``test_a_call_that_a_cap_refuses_does_not_spend_the_ceiling`` and
  ``test_the_member_and_org_caps_run_first_and_in_order``.
* ``take`` never starts a new second (drops the window reset) -> ``test_a_new_second_starts_a_new_count``.
* ``_count`` keyed by org (a dict per org) -> ``test_the_count_is_global_across_orgs_and_holds_no_tenant_data``.
* ``take_call`` drops the ceiling call -> ``test_past_the_ceiling_the_route_answers_429_with_a_wait``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import door_limiter, get_settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.maps import process_cap, street_map
from gateway.routes import maps as maps_routes

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/maps/street_map_fixture.pmtiles"
HELD = "/maps/tiles/0/0/0"
T0 = 1_800_000_030.25


@pytest.fixture(autouse=True)
def _fresh(monkeypatch: pytest.MonkeyPatch) -> Any:
    process_cap.reset()
    street_map.reset()
    monkeypatch.setattr(get_settings(), "maps_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "crm_map_orgs", "", raising=False)
    monkeypatch.setattr(get_settings(), "maps_pmtiles_path", str(FIXTURE), raising=False)
    monkeypatch.setattr(process_cap.time, "time", lambda: T0)
    yield
    process_cap.reset()
    street_map.reset()


class _Stub:
    """The member and org caps, stubbed. ``calls`` holds (org, action, address)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []
        self.refuse: set[str] = set()

    async def take(self, org: str, door: str, action: str, addr: str, windows: Any, **kw: Any) -> Any:
        self.calls.append((org, action, addr))
        ok = action not in self.refuse
        return door_limiter.Verdict(allowed=ok, retry_after=0 if ok else 7)

    def actions(self) -> list[str]:
        return [a for _, a, _ in self.calls]


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch) -> _Stub:
    stub = _Stub()
    monkeypatch.setattr(door_limiter, "take", stub.take)
    return stub


def _client(org: str = "org-a", email: str = "ana@alpha.example") -> TestClient:
    app = FastAPI()
    app.include_router(maps_routes.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=email, role=UserRole.EMPLOYEE, organization_id=org,
        access=build_access([], roles=["member"]))
    return TestClient(app)


def test_the_ceiling_is_50_calls_a_second() -> None:
    assert process_cap.CEILING == 50


def test_past_the_ceiling_the_route_answers_429_with_a_wait(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process_cap, "CEILING", 2)
    c = _client()
    assert c.get(HELD).status_code == 200
    assert c.get("/maps/boundary/countries").status_code == 200, "both routes share the ceiling"
    res = c.get(HELD)
    assert res.status_code == 429
    assert res.json()["detail"]["code"] == "maps_busy"
    assert res.headers["retry-after"] == "1"


def test_a_new_second_starts_a_new_count(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process_cap, "CEILING", 1)
    clock = [T0]
    monkeypatch.setattr(process_cap.time, "time", lambda: clock[0])
    assert process_cap.take() == 0
    assert process_cap.take() == 1
    clock[0] = T0 + 1
    assert process_cap.take() == 0


def test_the_member_and_org_caps_run_first_and_in_order(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    """Under the ceiling, the member cap and then the org cap still decide."""
    c = _client()
    assert c.get(HELD).status_code == 200
    assert seen.actions() == ["call", "org"]
    seen.calls.clear()
    seen.refuse = {"call"}
    res = c.get(HELD)
    assert res.status_code == 429 and res.headers["retry-after"] == "7"
    assert seen.actions() == ["call"], "a member refusal stops before the org cap"
    seen.calls.clear()
    seen.refuse = {"org"}
    res = c.get(HELD)
    assert res.status_code == 429 and res.headers["retry-after"] == "7"
    assert seen.actions() == ["call", "org"]


def test_a_call_that_a_cap_refuses_does_not_spend_the_ceiling(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    """One member that floods past its own cap must not drain the ceiling of the others."""
    monkeypatch.setattr(process_cap, "CEILING", 2)
    c = _client()
    seen.refuse = {"call"}
    for _ in range(10):
        assert c.get(HELD).headers["retry-after"] == "7"
    seen.refuse = set()
    assert c.get(HELD).status_code == 200
    assert c.get(HELD).status_code == 200


def test_the_count_is_global_across_orgs_and_holds_no_tenant_data(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process_cap, "CEILING", 2)
    assert _client("org-a", "ana@alpha.example").get(HELD).status_code == 200
    assert _client("org-b", "bob@beta.example").get(HELD).status_code == 200
    res = _client("org-c", "cy@gamma.example").get(HELD)
    assert res.status_code == 429, "a third org shares the one count"
    body = res.text + str(res.headers)
    for secret in ("org-a", "org-b", "org-c", "ana@", "bob@", "cy@"):
        assert secret not in body
    state = {k: v for k, v in vars(process_cap).items() if not k.startswith("__")}
    for v in state.values():
        assert not isinstance(v, (dict, list, set)), "the counter holds a number, not a map of tenants"
    assert isinstance(process_cap._count, int) and isinstance(process_cap._second, int)


def test_the_ceiling_uses_no_redis_and_no_tenant() -> None:
    src = Path(process_cap.__file__).read_text(encoding="utf-8")
    assert "tenant_redis" not in src.replace("``acb_common.tenant_redis``", "")
    assert "redis" not in "".join(
        line for line in src.splitlines() if line.startswith(("import ", "from ")))
