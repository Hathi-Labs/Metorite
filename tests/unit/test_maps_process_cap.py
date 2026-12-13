"""STU-MAPS MAPS-CAP (task 6292) — the two process budgets of the map routes.

Code: ``apps/services/gateway/gateway/maps/process_cap.py``, ``_read_leaf`` in
``street_map.py`` and ``take_call`` in ``gateway/routes/maps.py``. The member
cap and the org cap run on a stub of ``door_limiter.take``, so no Redis is
needed (CI has none).

Mutations run on 2026-12-13, each one turned a named case red:

* the total never refuses (``> limit`` -> ``False``) ->
  ``test_past_the_total_ceiling_the_route_answers_429_with_a_wait``.
* the route drops the ``Retry-After`` of the ceiling -> the same case.
* the ceiling runs BEFORE the member and org caps ->
  ``test_a_call_that_a_cap_refuses_does_not_spend_the_ceiling``.
* the window never resets -> ``test_a_new_second_starts_a_new_count``.
* ``_read_leaf`` drops ``take_leaf`` -> ``test_a_spent_leaf_budget_parses_nothing``.
* ``_read_leaf`` counts a hit too (the count moves to ``_leaf_entries``) ->
  ``test_a_burst_of_cache_hits_above_the_leaf_budget_passes``.
* the route drops the ``LeafBudgetSpent`` catch -> ``test_a_spent_leaf_budget_is_429_with_a_wait``.
* the counts hold a map of orgs -> ``test_the_counts_are_global_and_hold_no_tenant_data``.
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
from pmtiles.tile import Entry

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


def test_the_two_numbers() -> None:
    assert process_cap.CEILING == 300
    assert process_cap.LEAF_BUDGET == 25


def test_past_the_total_ceiling_the_route_answers_429_with_a_wait(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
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


def test_the_counts_are_global_and_hold_no_tenant_data(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process_cap, "CEILING", 2)
    assert _client("org-a", "ana@alpha.example").get(HELD).status_code == 200
    assert _client("org-b", "bob@beta.example").get(HELD).status_code == 200
    res = _client("org-c", "cy@gamma.example").get(HELD)
    assert res.status_code == 429, "a third org shares the one count"
    body = res.text + str(res.headers)
    for secret in ("org-a", "org-b", "org-c", "ana@", "bob@", "cy@"):
        assert secret not in body
    assert all(isinstance(v, int) for v in process_cap._state.values()), "numbers only, no map of tenants"


def test_the_ceiling_uses_no_redis_and_no_tenant() -> None:
    src = Path(process_cap.__file__).read_text(encoding="utf-8")
    assert "tenant_redis" not in src.replace("``acb_common.tenant_redis``", "")
    assert "redis" not in "".join(
        line for line in src.splitlines() if line.startswith(("import ", "from ")))


def _reader(monkeypatch: pytest.MonkeyPatch) -> tuple[street_map.StreetMap, list[int]]:
    """A reader on the fixture whose leaf parse is a counter, so no leaf file is needed."""
    parsed: list[int] = []

    def fake_parse(raw: bytes) -> list[Entry]:
        parsed.append(1)
        return []

    sm = street_map.StreetMap(FIXTURE)  # parses its root, before the counter
    monkeypatch.setattr(street_map, "deserialize_directory", fake_parse)
    return sm, parsed


def test_a_spent_leaf_budget_parses_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process_cap, "LEAF_BUDGET", 2)
    sm, parsed = _reader(monkeypatch)
    sm._leaf_entries(200, 10)
    sm._leaf_entries(300, 10)
    with pytest.raises(street_map.LeafBudgetSpent) as spent:
        sm._leaf_entries(400, 10)
    assert spent.value.retry_after == 1
    assert len(parsed) == 2, "the third leaf was not parsed"
    assert (400, 10) not in sm._bad_leaves, "a spent budget does not mark the leaf bad"
    process_cap.reset()
    sm._leaf_entries(400, 10)
    assert len(parsed) == 3


def test_a_burst_of_cache_hits_above_the_leaf_budget_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process_cap, "LEAF_BUDGET", 25)
    sm, parsed = _reader(monkeypatch)
    for _ in range(200):
        sm._leaf_entries(200, 10)
    assert len(parsed) == 1
    for _ in range(100):
        assert process_cap.take() == 0, "200 hits in a second stay under the total of 300"


def test_a_spent_leaf_budget_is_429_with_a_wait(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    def spent(*a: Any, **k: Any) -> Any:
        raise street_map.LeafBudgetSpent(1)

    monkeypatch.setattr(street_map, "_read_tile", spent)
    res = _client().get(HELD)
    assert res.status_code == 429
    assert res.json()["detail"]["code"] == "maps_busy"
    assert res.headers["retry-after"] == "1"


def test_the_order_is_member_then_org_then_process(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []
    real = process_cap.take
    monkeypatch.setattr(process_cap, "take", lambda: (order.append("process"), real())[1])

    async def fake(org: str, door: str, action: str, addr: str, windows: Any, **kw: Any) -> Any:
        order.append(action)
        return door_limiter.Verdict(allowed=True, retry_after=0)

    monkeypatch.setattr(door_limiter, "take", fake)
    assert _client().get(HELD).status_code == 200
    assert order == ["call", "org", "process"]
