"""STU-MAPS MAPS-CAP (task 6292) — the process budgets of the map routes.

Code: ``apps/services/gateway/gateway/maps/process_cap.py``, ``_leaf_entries``
and ``_read_leaf`` in ``street_map.py``, and ``take_call`` in
``gateway/routes/maps.py``. The member cap and the org cap run on a stub of
``door_limiter.take``, so no Redis is needed (CI has none).

Mutations run on 2026-12-13, each one turned a named case red:

* the total never refuses (``>= CEILING`` -> ``False``) ->
  ``test_past_the_total_ceiling_the_route_answers_429_with_a_wait``.
* the route drops the ``Retry-After`` of the ceiling -> the same case.
* the ceiling runs BEFORE the member and org caps ->
  ``test_a_call_that_a_cap_refuses_does_not_spend_the_ceiling``.
* the window never resets -> ``test_a_new_second_starts_a_new_count``.
* ``_read_leaf`` drops ``take_leaf`` -> ``test_a_spent_leaf_budget_parses_nothing``.
* ``_read_leaf`` counts a hit too (the count moves to ``_leaf_entries``) ->
  ``test_a_burst_of_cache_hits_above_the_leaf_budget_passes``.
* the route maps ``LeafBudgetSpent`` to 503 -> ``test_a_spent_leaf_budget_is_429_with_a_wait``.
* ``_read_tile`` turns ``LeafBudgetSpent`` into ``StreetMapMissing`` (a 503) -> the same
  case, because it keeps the real ``_read_tile`` (fix round 1, P6).

Fix round 1 (the Opus review of PR 4579):

* no share check -> ``test_one_org_takes_at_most_its_share_of_the_leaf_budget`` and
  ``test_a_flood_of_one_org_leaves_the_other_orgs_their_parses``.
* a share refusal spends the budget of the process -> the first of the two.
* an org goes into the share on a refusal, or the share is not emptied in a new
  second -> ``test_the_share_holds_at_most_the_budget_and_only_one_second``.
* the route does not pass the org -> ``test_the_route_charges_the_parse_to_the_org_of_the_session``.
* no lock for each leaf -> ``test_concurrent_misses_of_one_leaf_parse_once_and_spend_once``.
* no check of a bad leaf inside the lock -> ``test_the_waiters_of_a_broken_leaf_do_not_parse_it_again``.
* the route logs no refusal, or logs each one ->
  ``test_a_process_refusal_logs_one_line_a_second_with_no_org``.
* the clock is read before the lock -> ``test_the_clock_is_monotonic_and_read_inside_the_lock``.
* a clock that goes back resets the window -> ``test_a_window_never_moves_back``.

Fix round 2 (the Opus re-review of PR 4579):

* ``take`` passes ``CEILING`` as the share (no call share) ->
  ``test_one_org_takes_at_most_its_share_of_the_ceiling`` and
  ``test_a_burst_of_one_org_leaves_the_other_orgs_their_calls``.
* ``_spend`` has no share check -> the same two cases and the two leaf share cases.
* ``get()`` catches ``LeafBudgetSpent`` and returns None (a blank 204) ->
  ``test_a_spent_leaf_budget_is_429_through_the_real_get``.
"""

from __future__ import annotations

import re
import threading
import time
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
WAIT_S = 10.0


@pytest.fixture(autouse=True)
def _fresh(monkeypatch: pytest.MonkeyPatch) -> Any:
    process_cap.reset()
    street_map.reset()
    monkeypatch.setattr(get_settings(), "maps_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "crm_map_orgs", "", raising=False)
    monkeypatch.setattr(get_settings(), "maps_pmtiles_path", str(FIXTURE), raising=False)
    monkeypatch.setattr(process_cap, "_clock", lambda: T0)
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


class _Log:
    """The logger of the route, recorded."""

    def __init__(self) -> None:
        self.lines: list[tuple[str, dict[str, Any]]] = []

    def warning(self, event: str, **kw: Any) -> None:
        self.lines.append((event, kw))

    info = error = warning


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


def _run(target: Any, count: int) -> list[Any]:
    """Run *target* in *count* threads that start together. Each result, or the raise."""
    out: list[Any] = [None] * count
    start = threading.Barrier(count)

    def one(i: int) -> None:
        start.wait(WAIT_S)
        try:
            out[i] = target(i)
        except Exception as exc:  # the test reads each raise
            out[i] = exc

    threads = [threading.Thread(target=one, args=(i,), daemon=True) for i in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(WAIT_S)
    assert not any(t.is_alive() for t in threads), "a thread did not end"
    return out


def test_the_numbers() -> None:
    assert process_cap.CEILING == 300
    assert process_cap.CEILING_SHARE == 100
    assert process_cap.LEAF_BUDGET == 25
    assert process_cap.LEAF_SHARE == 6
    # The docs say: four orgs at their share leave 1 parse, and five take all 25.
    assert 4 * process_cap.LEAF_SHARE < process_cap.LEAF_BUDGET <= 5 * process_cap.LEAF_SHARE
    # Two orgs at their call share leave 100 calls, and three take all 300.
    assert 2 * process_cap.CEILING_SHARE < process_cap.CEILING <= 3 * process_cap.CEILING_SHARE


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
    monkeypatch.setattr(process_cap, "_clock", lambda: clock[0])
    assert process_cap.take("org-a") == (0, "")
    assert process_cap.take("org-a") == (1, process_cap.REFUSED_CALLS)
    clock[0] = T0 + 1
    assert process_cap.take("org-a") == (0, "")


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


def test_the_ceiling_is_one_count_for_all_orgs(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    """The ceiling is one count for all orgs. Only the shares hold org ids, for one
    second (``test_the_call_share_holds_at_most_the_ceiling_and_only_one_second``)."""
    monkeypatch.setattr(process_cap, "CEILING", 2)
    assert _client("org-a", "ana@alpha.example").get(HELD).status_code == 200
    assert _client("org-b", "bob@beta.example").get(HELD).status_code == 200
    res = _client("org-c", "cy@gamma.example").get(HELD)
    assert res.status_code == 429, "a third org shares the one count"
    body = res.text + str(res.headers)
    for secret in ("org-a", "org-b", "org-c", "ana@", "bob@", "cy@"):
        assert secret not in body
    assert all(isinstance(v, int) for v in process_cap._state.values()), "numbers only"
    assert process_cap._call_shares == {"org-a": 1, "org-b": 1}, "a refused call is not kept"
    assert process_cap._leaf_shares == {}, "the fixture tile has no leaf, so no leaf share moved"


def test_the_ceiling_uses_no_redis_and_no_tenant() -> None:
    src = Path(process_cap.__file__).read_text(encoding="utf-8")
    assert "tenant_redis" not in src.replace("``acb_common.tenant_redis``", "")
    assert "redis" not in "".join(
        line for line in src.splitlines() if line.startswith(("import ", "from ")))


def _reader(monkeypatch: pytest.MonkeyPatch, parse: Any = None) -> tuple[street_map.StreetMap, list[int]]:
    """A reader on the fixture whose leaf parse is a counter, so no leaf file is needed."""
    parsed: list[int] = []

    def fake_parse(raw: bytes) -> list[Entry]:
        parsed.append(1)
        return parse(raw) if parse else []

    sm = street_map.StreetMap(FIXTURE)  # parses its root, before the counter
    monkeypatch.setattr(street_map, "deserialize_directory", fake_parse)
    return sm, parsed


def test_a_spent_leaf_budget_parses_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process_cap, "LEAF_BUDGET", 2)
    sm, parsed = _reader(monkeypatch)
    try:
        sm._leaf_entries(200, 10, "org-a")
        sm._leaf_entries(300, 10, "org-a")
        with pytest.raises(street_map.LeafBudgetSpent) as spent:
            sm._leaf_entries(400, 10, "org-b")
        assert spent.value.retry_after == 1
        assert spent.value.kind == process_cap.REFUSED_LEAF
        assert len(parsed) == 2, "the third leaf was not parsed"
        assert (400, 10) not in sm._bad_leaves, "a spent budget does not mark the leaf bad"
        process_cap.reset()
        sm._leaf_entries(400, 10, "org-b")
        assert len(parsed) == 3
    finally:
        sm.close()


def test_a_burst_of_cache_hits_above_the_leaf_budget_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process_cap, "LEAF_BUDGET", 25)
    sm, parsed = _reader(monkeypatch)
    try:
        for _ in range(200):
            sm._leaf_entries(200, 10, "org-a")
        assert len(parsed) == 1
        for _ in range(100):
            assert process_cap.take("org-a") == (0, ""), "200 hits in a second stay under the total of 300"
    finally:
        sm.close()


def test_a_spent_leaf_budget_is_429_with_a_wait(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real ``_read_tile`` runs. Only ``StreetMap.get`` raises, so a change
    that answers a spent budget with 503 or 500 fails here (R7)."""
    def spent(self: Any, *a: Any, **k: Any) -> Any:
        raise street_map.LeafBudgetSpent(1)

    monkeypatch.setattr(street_map.StreetMap, "get", spent)
    res = _client().get(HELD)
    assert res.status_code == 429
    assert res.json()["detail"]["code"] == "maps_busy"
    assert res.headers["retry-after"] == "1"


def test_the_order_is_member_then_org_then_process(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []
    real = process_cap.take
    monkeypatch.setattr(process_cap, "take", lambda org: (order.append("process"), real(org))[1])

    async def fake(org: str, door: str, action: str, addr: str, windows: Any, **kw: Any) -> Any:
        order.append(action)
        return door_limiter.Verdict(allowed=True, retry_after=0)

    monkeypatch.setattr(door_limiter, "take", fake)
    assert _client().get(HELD).status_code == 200
    assert order == ["call", "org", "process"]


# ── Fix round 1, P1: a share of the leaf budget for each org ────────────────


def test_one_org_takes_at_most_its_share_of_the_leaf_budget() -> None:
    for _ in range(6):
        assert process_cap.take_leaf("org-a") == (0, "")
    assert process_cap.take_leaf("org-a") == (1, process_cap.REFUSED_LEAF_SHARE)
    assert process_cap._state["leaves"] == 6, "a share refusal spends no unit of the process"
    for org in ("org-b", "org-c", "org-d"):
        for _ in range(6):
            assert process_cap.take_leaf(org) == (0, "")
    assert process_cap.take_leaf("org-e") == (0, ""), "four orgs at their share leave 1"
    assert process_cap.take_leaf("org-f") == (1, process_cap.REFUSED_LEAF)
    assert process_cap._state["leaves"] == 25


def test_a_flood_of_one_org_leaves_the_other_orgs_their_parses(monkeypatch: pytest.MonkeyPatch) -> None:
    """The failure of the review: one org at its legal 60 calls a second, each on
    a cold leaf. It parses 6, and another org still parses each leaf of its view."""
    sm, parsed = _reader(monkeypatch)
    try:
        refused = 0
        for i in range(60):
            try:
                sm._leaf_entries(1_000 + i * 10, 10, "org-flood")
            except street_map.LeafBudgetSpent as busy:
                assert busy.kind == process_cap.REFUSED_LEAF_SHARE
                refused += 1
        assert (len(parsed), refused) == (6, 54)
        for i in range(3):
            sm._leaf_entries(90_000 + i * 10, 10, "org-calm")
        assert len(parsed) == 9, "the calm org parses each of its 3 leaves"
    finally:
        sm.close()


def test_the_share_holds_at_most_the_budget_and_only_one_second(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [T0]
    monkeypatch.setattr(process_cap, "_clock", lambda: clock[0])
    for i in range(1_000):
        process_cap.take_leaf(f"org-{i}")
    assert len(process_cap._leaf_shares) == process_cap.LEAF_BUDGET, "only an org that parsed is kept"
    clock[0] = T0 + 1
    assert process_cap.take_leaf("org-late") == (0, "")
    assert process_cap._leaf_shares == {"org-late": 1}, "a new second empties the share"


def test_the_route_charges_the_parse_to_the_org_of_the_session(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    """The whole path: the session, the route, the real ``asyncio.to_thread``, the
    reader and the LRU. The root of the open map points at one leaf."""
    opened = street_map._open()
    opened._root = [Entry(tile_id=0, offset=0, length=10, run_length=0)]
    parsed: list[int] = []
    monkeypatch.setattr(street_map, "deserialize_directory", lambda raw: (parsed.append(1), [])[1])
    assert _client("org-a", "ana@alpha.example").get(HELD).status_code == 204
    assert process_cap._leaf_shares == {"org-a": 1}
    assert _client("org-b", "bob@beta.example").get(HELD).status_code == 204
    assert process_cap._leaf_shares == {"org-a": 1}, "a hit of the LRU spends nothing"
    assert len(parsed) == 1


def test_a_spent_leaf_budget_is_429_through_the_real_get(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    """The same path through the real ``get()``. A change that caught the spent
    budget inside the reader and drew nothing (a blank 204) fails here."""
    monkeypatch.setattr(process_cap, "LEAF_BUDGET", 0)
    opened = street_map._open()
    opened._root = [Entry(tile_id=0, offset=0, length=10, run_length=0)]
    parsed: list[int] = []
    monkeypatch.setattr(street_map, "deserialize_directory", lambda raw: (parsed.append(1), [])[1])
    res = _client("org-a", "ana@alpha.example").get(HELD)
    assert res.status_code == 429
    assert res.json()["detail"]["code"] == "maps_busy"
    assert res.headers["retry-after"] == "1"
    assert parsed == []


# ── Fix round 1, P2: one parse for the concurrent misses of one leaf ────────


def test_concurrent_misses_of_one_leaf_parse_once_and_spend_once(monkeypatch: pytest.MonkeyPatch) -> None:
    release = threading.Event()
    entered = threading.Event()

    def slow(raw: bytes) -> list[Entry]:
        entered.set()
        assert release.wait(WAIT_S)
        return [Entry(tile_id=7, offset=0, length=1, run_length=1)]

    sm, parsed = _reader(monkeypatch, slow)
    try:
        def ask(i: int) -> Any:
            return sm._leaf_entries(200, 10, ("org-a", "org-b")[i % 2])

        def let_go() -> None:
            assert entered.wait(WAIT_S)
            time.sleep(0.3)  # the other threads pile up on the leaf
            release.set()

        helper = threading.Thread(target=let_go, daemon=True)
        helper.start()
        out = _run(ask, 8)
        helper.join(WAIT_S)
        assert len(parsed) == 1, "one parse serves each caller"
        assert all(isinstance(o, list) and o and o[0].tile_id == 7 for o in out), out
        assert process_cap._state["leaves"] == 1
        assert sum(process_cap._leaf_shares.values()) == 1, "one unit, charged to one org"
        assert sm._leaf_locks == {}, "the lock of the leaf goes when no caller holds it"
    finally:
        release.set()
        sm.close()


def test_a_spent_budget_refuses_each_waiter_and_marks_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process_cap, "LEAF_BUDGET", 0)
    sm, parsed = _reader(monkeypatch)
    try:
        out = _run(lambda i: sm._leaf_entries(200, 10, f"org-{i}"), 6)
        assert all(isinstance(o, street_map.LeafBudgetSpent) and o.kind == process_cap.REFUSED_LEAF for o in out), out
        assert parsed == []
        assert (200, 10) not in sm._bad_leaves
        assert sm._leaf.cache_info().currsize == 0, "the LRU keeps no raise"
        assert sm._leaf_locks == {}, "a refusal leaves no lock behind"
        monkeypatch.setattr(process_cap, "LEAF_BUDGET", 25)
        sm._leaf_entries(200, 10, "org-0")
        assert len(parsed) == 1
    finally:
        sm.close()


def test_a_share_refusal_never_passes_to_a_waiter_of_another_org(monkeypatch: pytest.MonkeyPatch) -> None:
    """Org A spent its share and holds the lock of the leaf. Org B waits on that
    lock, then asks the budget for its own org, and parses."""
    for _ in range(process_cap.LEAF_SHARE):
        process_cap.take_leaf("org-a")
    real = process_cap.take_leaf
    a_inside, a_go = threading.Event(), threading.Event()

    def held(org: str | None) -> tuple[int, str]:
        if org == "org-a":
            a_inside.set()
            assert a_go.wait(WAIT_S)
        return real(org)

    monkeypatch.setattr(process_cap, "take_leaf", held)
    sm, parsed = _reader(monkeypatch)
    out: dict[str, Any] = {}

    def ask(org: str) -> None:
        try:
            out[org] = sm._leaf_entries(200, 10, org)
        except street_map.LeafBudgetSpent as exc:
            out[org] = exc

    try:
        first = threading.Thread(target=ask, args=("org-a",), daemon=True)
        first.start()
        assert a_inside.wait(WAIT_S)
        second = threading.Thread(target=ask, args=("org-b",), daemon=True)
        second.start()
        time.sleep(0.2)  # org B waits on the lock of the leaf
        a_go.set()
        first.join(WAIT_S)
        second.join(WAIT_S)
        assert isinstance(out["org-a"], street_map.LeafBudgetSpent)
        assert out["org-a"].kind == process_cap.REFUSED_LEAF_SHARE
        assert out["org-b"] == [], "org B parsed with its own share"
        assert len(parsed) == 1
    finally:
        a_go.set()
        sm.close()


def test_the_waiters_of_a_broken_leaf_do_not_parse_it_again(monkeypatch: pytest.MonkeyPatch) -> None:
    release = threading.Event()
    entered = threading.Event()

    def broken(raw: bytes) -> list[Entry]:
        entered.set()
        assert release.wait(WAIT_S)
        raise ValueError("a bad varint")

    sm, parsed = _reader(monkeypatch, broken)
    try:
        def let_go() -> None:
            assert entered.wait(WAIT_S)
            time.sleep(0.3)
            release.set()

        helper = threading.Thread(target=let_go, daemon=True)
        helper.start()
        out = _run(lambda i: sm._leaf_entries(200, 10, "org-a"), 6)
        helper.join(WAIT_S)
        assert all(isinstance(o, street_map.StreetMapMissing) for o in out), out
        assert len(parsed) == 1, "the first caller marks the leaf bad, and the others read the mark"
        assert (200, 10) in sm._bad_leaves
        assert sm._leaf_locks == {}, "a broken leaf leaves no lock behind"
    finally:
        release.set()
        sm.close()


# ── Fix round 1, P3: a process refusal writes a line ────────────────────────


def test_a_process_refusal_logs_one_line_a_second_with_no_org(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    log = _Log()
    monkeypatch.setattr(maps_routes, "_log", log)
    monkeypatch.setattr(process_cap, "CEILING", 0)
    clock = [T0]
    monkeypatch.setattr(process_cap, "_clock", lambda: clock[0])
    c = _client("org-secret-77", "zed@secret.example")
    for _ in range(5):
        assert c.get(HELD).status_code == 429
    assert log.lines == [("maps.process_busy", {"kind": "calls", "refused": 1})]
    clock[0] = T0 + 1
    assert c.get(HELD).status_code == 429
    assert log.lines[1:] == [("maps.process_busy", {"kind": "calls", "refused": 5})]

    monkeypatch.setattr(process_cap, "CEILING", 300)

    def spent(self: Any, *a: Any, **k: Any) -> Any:
        raise street_map.LeafBudgetSpent(1, process_cap.REFUSED_LEAF_SHARE)

    monkeypatch.setattr(street_map.StreetMap, "get", spent)
    assert c.get(HELD).status_code == 429
    assert log.lines[2:] == [("maps.process_busy", {"kind": "leaf_share", "refused": 1})]
    text = repr(log.lines)
    for secret in ("org-secret-77", "zed@", "secret.example"):
        assert secret not in text


def test_a_refusal_kind_is_one_of_four() -> None:
    assert {"calls", "call_share", "leaf", "leaf_share"} == process_cap._KINDS
    with pytest.raises(ValueError):
        process_cap.refused("org-a")


# ── Fix round 1, P4: the clock ──────────────────────────────────────────────


class _SpyLock:
    def __init__(self) -> None:
        self.inner = threading.Lock()
        self.held = False

    def __enter__(self) -> None:
        self.inner.acquire()
        self.held = True

    def __exit__(self, *exc: Any) -> None:
        self.held = False
        self.inner.release()


def test_the_clock_is_monotonic_and_read_inside_the_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    src = Path(process_cap.__file__).read_text(encoding="utf-8")
    assert re.search(r"^_clock: Callable\[\[\], float\] = time\.monotonic$", src, re.MULTILINE)
    spy = _SpyLock()
    reads: list[bool] = []
    monkeypatch.setattr(process_cap, "_lock", spy)
    monkeypatch.setattr(process_cap, "_clock", lambda: (reads.append(spy.held), T0)[1])
    process_cap.take("org-a")
    process_cap.take_leaf("org-a")
    process_cap.refused(process_cap.REFUSED_CALLS)
    assert reads == [True, True, True]


def test_a_window_never_moves_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process_cap, "CEILING", 1)
    monkeypatch.setattr(process_cap, "LEAF_BUDGET", 1)
    clock = [T0 + 1]
    monkeypatch.setattr(process_cap, "_clock", lambda: clock[0])
    assert process_cap.take("org-a") == (0, "")
    assert process_cap.take_leaf("org-a") == (0, "")
    clock[0] = T0
    assert process_cap.take("org-b")[0] >= 1, "a clock that goes back stays in the newer window"
    assert process_cap.take_leaf("org-b")[0] >= 1
    assert process_cap._state["call_s"] == process_cap._state["leaf_s"] == int(T0) + 1


# ── Fix round 1, P5: one uvicorn process ────────────────────────────────────


def test_the_gateway_runs_one_uvicorn_process() -> None:
    """The budgets are the bound of the whole gateway only with one worker. The
    docstring says so. It names the unit file, the fence that reads each unit
    file for ``--workers`` and ``WEB_CONCURRENCY``, and the gap of the box
    ``.env``. This case does not read the units again: one reader is enough."""
    doc = process_cap.__doc__ or ""
    for word in ("--workers", "WEB_CONCURRENCY", "deploy/hostinger/acb-gateway.service",
                 "/opt/acb/app/.env", "test_the_gateway_unit_runs_one_process_for_the_hello_rule"):
        assert word in doc, word
    fence = (ROOT / "tests/unit/test_sandbox_broker_socket.py").read_text(encoding="utf-8")
    assert "def test_the_gateway_unit_runs_one_process_for_the_hello_rule(" in fence
    assert "WEB_CONCURRENCY=" in fence and "--workers" in fence


# ── Fix round 2: a share of the ceiling for each org ────────────────────────


def test_one_org_takes_at_most_its_share_of_the_ceiling() -> None:
    for _ in range(100):
        assert process_cap.take("org-a") == (0, "")
    assert process_cap.take("org-a") == (1, process_cap.REFUSED_CALL_SHARE)
    assert process_cap._state["calls"] == 100, "a share refusal spends no call of the process"
    for org in ("org-b", "org-c"):
        for _ in range(100):
            assert process_cap.take(org) == (0, "")
    assert process_cap.take("org-d") == (1, process_cap.REFUSED_CALLS), "three orgs take all 300"
    assert process_cap._state["calls"] == 300


def test_a_burst_of_one_org_leaves_the_other_orgs_their_calls(seen: _Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    """The failure of the re-review, on a small scale (30 calls, a share of 10):
    one member sends its minute in one burst. The member and org caps let it
    pass, because their windows are fixed. Another org still gets each call."""
    monkeypatch.setattr(process_cap, "CEILING", 30)
    monkeypatch.setattr(process_cap, "CEILING_SHARE", 10)
    log = _Log()
    monkeypatch.setattr(maps_routes, "_log", log)
    burst = _client("org-burst", "bo@burst.example")
    codes = [burst.get(HELD).status_code for _ in range(40)]
    assert codes.count(200) == 10 and codes.count(429) == 30
    assert log.lines[0] == ("maps.process_busy", {"kind": "call_share", "refused": 1})
    calm = _client("org-calm", "cy@calm.example")
    assert [calm.get(HELD).status_code for _ in range(10)] == [200] * 10
    assert process_cap._state["calls"] == 20


def test_the_call_share_holds_at_most_the_ceiling_and_only_one_second(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [T0]
    monkeypatch.setattr(process_cap, "_clock", lambda: clock[0])
    for i in range(1_000):
        process_cap.take(f"org-{i}")
    assert len(process_cap._call_shares) == process_cap.CEILING, "only an org that passed is kept"
    clock[0] = T0 + 1
    assert process_cap.take("org-late") == (0, "")
    assert process_cap._call_shares == {"org-late": 1}, "a new second empties the share"
