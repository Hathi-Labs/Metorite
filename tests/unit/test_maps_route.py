"""STU-MAPS MAPS-2 slice A (task 6250) — the road route of ``POST /maps/route``.

Spec: ``project-docs/specs/ai_studio_rows/STU-MAPS.md``, MAPS-2 D1 to D5, done-when 1 to 5 and 13.
Code: ``apps/services/gateway/gateway/routes/maps.py`` (``route``), ``gateway/maps/openrouteservice.py``
and ``gateway/maps/line.py``.

No case calls the service. Each case replaces ``outbound_guard.request_https`` with a fake that
answers the JSON shape of the openrouteservice directions API, as the public docs give it (the
answers are built, not recorded). Redis is an in-memory fake behind ``tenant_redis``. The route runs
no SQL, so no R8 twin exists.

Mutations run on 2026-12-13, each one turned a named case red:

* ``route`` drops its flag check -> ``test_an_org_off_the_route_flag_gets_the_one_404_and_no_call``.
* ``route_on`` skips ``tiles_on`` -> ``test_the_route_flag_needs_the_tiles_too``.
* ``request_body`` sends ``[lat, lng]`` -> ``test_two_points_give_the_result_of_d4``.
* ``route`` counts a cache hit (``take_route`` before ``_cached``) -> ``test_the_second_call_hits_the_cache_and_spends_nothing``.
* ``route`` drops the ``refund_day`` of a provider 429 -> ``test_a_provider_429_is_busy_and_gives_the_count_back``.
* ``fit`` keeps the whole line -> ``test_a_long_line_fits_and_stays_within_50_m``.
* ``lookup`` logs ``answer.body`` -> ``test_no_log_and_no_answer_holds_a_coordinate_the_key_or_the_error_text``.
"""

from __future__ import annotations

import json
import math
import random
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import door_limiter, get_settings, tenant_redis
from acb_common.maps_flag import route_on
from acb_common.tenant_redis import TenantRedis
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway import outbound_guard
from gateway.maps import line as route_line
from gateway.maps import openrouteservice as ors
from gateway.routes import maps as maps_routes
from redis.exceptions import ConnectionError as RedisConnectionError

ROOT = Path(__file__).resolve().parents[2]
ORG = "org-a"
ANA = "ana@alpha.example"
KEY = "ors-test-KEY-6250-do-not-log"
NOW = datetime(2026, 12, 13, 10, 0, 0, tzinfo=UTC)
#: Two points in Bengaluru: MG Road and Lalbagh. Their text must never reach a log.
A = {"lat": 12.975601, "lng": 77.606543}
B = {"lat": 12.950743, "lng": 77.584777}
C = {"lat": 12.934533, "lng": 77.610116}
#: The text of an error of the service holds the coordinates, as the real service does.
ERROR_TEXT = "Could not find routable point within a radius of 350.0 meters of specified coordinate 1: 77.5847770 12.9507430."


# ── The fakes ──────────────────────────────────────────────────────────────────────────────────


class _Raw:
    """An in-memory Redis: the get and setex of the cache, the pipeline of the caps, the decrby of
    a refund. It keeps each raw key. ``fail`` names the operations that raise."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.keys: list[str] = []
        self.fail: set[str] = set()

    def _check(self, op: str) -> None:
        if op in self.fail:
            raise RedisConnectionError("down")

    async def get(self, k: str) -> Any:
        self._check("get")
        self.keys.append(k)
        return self.data.get(k)

    async def setex(self, k: str, seconds: int, value: Any) -> Any:
        self._check("setex")
        self.keys.append(k)
        self.data[k] = value
        return True

    async def decrby(self, k: str, amount: int = 1) -> Any:
        self._check("decrby")
        self.keys.append(k)
        self.data[k] = int(self.data.get(k, 0)) - amount
        return self.data[k]

    def pipeline(self, transaction: bool = False) -> Any:
        owner = self

        class _P:
            def __init__(self) -> None:
                self.ops: list[tuple[str, str]] = []

            def incr(self, k: str, amount: int = 1) -> Any:
                self.ops.append(("incr", k))
                return self

            def expireat(self, k: str, when: int) -> Any:
                self.ops.append(("end", k))
                return self

            async def execute(self) -> list[Any]:
                owner._check("pipeline")
                out: list[Any] = []
                for op, k in self.ops:
                    owner.keys.append(k)
                    if op == "incr":
                        owner.data[k] = int(owner.data.get(k, 0)) + 1
                        out.append(owner.data[k])
                    else:
                        out.append(True)
                return out

        return _P()

    def count(self, part: str) -> int:
        return sum(int(v) for k, v in self.data.items() if part in k and not isinstance(v, str))


class _Log:
    def __init__(self) -> None:
        self.lines: list[tuple[str, str, dict[str, Any]]] = []

    def _add(self, level: str, event: str, **kw: Any) -> None:
        self.lines.append((level, event, kw))

    def info(self, event: str, **kw: Any) -> None:
        self._add("info", event, **kw)

    def warning(self, event: str, **kw: Any) -> None:
        self._add("warning", event, **kw)

    def text(self) -> str:
        return json.dumps(self.lines, default=str)


class _Wire:
    """The fake of ``request_https``. It records each call and gives the next answer."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.answer: outbound_guard.Answer | BaseException = _answer(200, _ors(_bengaluru_line()))

    async def __call__(self, method: str, url: str, **kw: Any) -> outbound_guard.Answer:
        self.calls.append({"method": method, "url": url, **kw})
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer


def _answer(status: int, body: Any, headers: dict[str, str] | None = None, cut: bool = False) -> outbound_guard.Answer:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return outbound_guard.Answer(status_code=status, body=raw, headers=httpx.Headers(headers or {}), cut=cut)


def _bengaluru_line() -> list[tuple[float, float]]:
    """A road line from A to B, as ``(lng, lat)`` pairs at precision 5."""
    return [(77.60654, 12.9756), (77.60401, 12.97338), (77.59874, 12.96912), (77.59302, 12.96155),
            (77.58851, 12.95533), (77.58478, 12.95074)]


def _ors(points: list[tuple[float, float]], legs: int = 1, steps: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """A directions answer of openrouteservice in JSON (the public docs): ``routes[0]`` with a
    summary, one segment for each leg with its steps, a bbox and the line as an encoded polyline."""
    segs = []
    for i in range(legs):
        segs.append({
            "distance": 2150.4 + i, "duration": 301.6 + i,
            "steps": steps if steps is not None else [
                {"distance": 410.2, "duration": 61.3, "type": 11, "instruction": "Head south on MG Road",
                 "name": "MG Road", "way_points": [0, 1]},
                {"distance": 1740.2, "duration": 240.3, "type": 1, "instruction": "Turn right onto Lalbagh Road",
                 "name": "Lalbagh Road", "way_points": [1, 5]},
                {"distance": 0.0, "duration": 0.0, "type": 10, "instruction": "Arrive at your destination, on the left",
                 "name": "-", "way_points": [5, 5]},
            ],
        })
    lngs = [p[0] for p in points]
    lats = [p[1] for p in points]
    return {
        "bbox": [min(lngs), min(lats), max(lngs), max(lats)],
        "routes": [{
            "summary": {"distance": 4300.8, "duration": 603.2},
            "segments": segs,
            "bbox": [min(lngs), min(lats), max(lngs), max(lats)],
            "geometry": route_line.encode(points),
            "way_points": [0, len(points) - 1],
        }],
        "metadata": {"attribution": "openrouteservice.org | OpenStreetMap contributors", "service": "routing"},
    }


@pytest.fixture
def raw(monkeypatch: pytest.MonkeyPatch) -> _Raw:
    store = _Raw()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(store))
    return store


@pytest.fixture
def wire(monkeypatch: pytest.MonkeyPatch) -> _Wire:
    w = _Wire()
    monkeypatch.setattr(outbound_guard, "request_https", w)
    return w


@pytest.fixture(autouse=True)
def _fresh_process_cap() -> Any:
    """Task 6411. A new process budget for each case. ``process_cap`` counts
    the calls of an org in each real second (CEILING_SHARE, 100). This file
    posts many calls for ORG, so on a fast runner one second held more than
    100. ``take_call`` then refused before the route wrote its audit, and the
    release of 2026-12-21 13:30 failed. ``test_maps_routes.py`` resets the same way."""
    from gateway.maps import process_cap

    process_cap.reset()
    yield
    process_cap.reset()


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> dict[str, float]:
    """The clock of the guard of the key, at :data:`NOW`, and a fresh guard for each case. A case
    moves time with ``clock["t"] += seconds``."""
    now = {"t": NOW.timestamp()}
    monkeypatch.setattr(ors, "_clock", lambda: now["t"])
    ors.key_guard().reset()
    yield now
    ors.key_guard().reset()


@pytest.fixture(autouse=True)
def audits(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Each audit event of the route, in place of a database write."""
    import acb_audit

    seen: list[Any] = []
    monkeypatch.setattr(acb_audit, "record", seen.append)
    return seen


@pytest.fixture
def logs(monkeypatch: pytest.MonkeyPatch, audits: list[Any]) -> tuple[_Log, list[Any]]:
    log = _Log()
    monkeypatch.setattr(maps_routes, "_log", log)
    monkeypatch.setattr(ors, "_log", log)
    return log, audits


@pytest.fixture
def flags(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The route flag, the map flags and the key. Each case starts with all of them on."""

    def set_(*, route: str = ORG, maps: str = ORG, crm: str = "", key: str = KEY) -> None:
        s = get_settings()
        monkeypatch.setattr(s, "maps_route_orgs", route, raising=False)
        monkeypatch.setattr(s, "maps_orgs", maps, raising=False)
        monkeypatch.setattr(s, "crm_map_orgs", crm, raising=False)
        monkeypatch.setattr(s, "maps_ors_api_key", key, raising=False)

    set_()
    monkeypatch.setattr(maps_routes, "_now", lambda: NOW)
    return set_


def _client(org: str | None = ORG, email: str | None = ANA) -> TestClient:
    app = FastAPI()
    app.include_router(maps_routes.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=email, role=UserRole.EMPLOYEE, organization_id=org,
        access=build_access([], roles=["member"]))
    return TestClient(app)


def _post(body: Any, client: TestClient | None = None) -> httpx.Response:
    c = client or _client()
    if isinstance(body, bytes | str):
        return c.post("/maps/route", content=body, headers={"Content-Type": "application/json"})
    return c.post("/maps/route", json=body)


def _code(res: httpx.Response) -> str:
    return res.json()["detail"]["code"]


# ── 1. The flag ───────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("which", ["route", "maps"])
def test_an_org_off_the_route_flag_gets_the_one_404_and_no_call(flags: Any, raw: _Raw, wire: _Wire, which: str) -> None:
    """Done-when 1: with the route flag off, or the tiles off, the route answers the one 404 body.
    No lookup runs, and no Redis key is touched."""
    flags(**{which: ""})
    res = _post({"points": [A, B]})
    assert res.status_code == 404
    assert res.json() == maps_routes.NOT_FOUND
    assert wire.calls == [] and raw.keys == []


def test_the_route_flag_needs_the_tiles_too(flags: Any) -> None:
    """D1: `route_on` is MAPS_ROUTE_ORGS AND `tiles_on`. CRM_MAP_ORGS opens the tiles, so it opens
    the route with the route flag. A session with no org is off."""
    flags(route="*", maps="")
    assert route_on(ORG) is False
    flags(route="*", maps="", crm=ORG)
    assert route_on(ORG) is True
    flags(route="org-b, ORG-A", maps="*")
    assert route_on(ORG) is True
    assert route_on(None) is False and route_on("") is False


# ── 2. The grammar, the longest route and the key ─────────────────────────────────────────────


@pytest.mark.parametrize("body", [
    b"not json",
    {"points": [A]},
    {"points": [A] * 26},
    {"points": [A, {"lat": 91, "lng": 77.6}]},
    {"points": [A, {"lat": 12.9, "lng": -180.5}]},
    {"points": [A, {"lat": "12.9", "lng": 77.6}]},
    {"points": [A, {"lat": True, "lng": 77.6}]},
    {"points": [A, {"lat": 12.9, "lng": 77.6, "name": "Lalbagh"}]},
    {"points": [A, B], "profile": "plane"},
    {"points": [A, B], "org": "org-b"},
    {"points": "A to B"},
    [A, B],
    {"points": [A, B], "profile": "car", "pad": "x" * 5000},
])
def test_a_body_outside_the_grammar_gets_400_never_404(flags: Any, raw: _Raw, wire: _Wire, body: Any) -> None:
    """D3 and D5: a bad body gets 400 `bad_map_request` with plain words, and no lookup. A name of a
    place, an org of the body and a body past 4 KiB are outside the grammar."""
    res = _post(body)
    assert res.status_code == 400, res.text
    assert _code(res) == "bad_map_request"
    assert wire.calls == []


def test_a_route_past_6000_km_is_too_long_before_any_lookup(flags: Any, raw: _Raw, wire: _Wire) -> None:
    """D3: the sum of the great-circle legs past 6,000 km gets 422 `route_too_long`, and no lookup
    and no count. Bengaluru to London is about 8,000 km."""
    res = _post({"points": [A, {"lat": 51.5074, "lng": -0.1278}]})
    assert res.status_code == 422 and _code(res) == "route_too_long"
    assert wire.calls == [] and raw.count(":maps:lookups:") == 0


def test_no_key_is_503_maps_route_unavailable_and_no_call(flags: Any, raw: _Raw, wire: _Wire) -> None:
    flags(key="  ")
    res = _post({"points": [A, B]})
    assert res.status_code == 503 and _code(res) == "maps_route_unavailable"
    # The key serves all of Metorite, so an admin of the org cannot repair it (fix round 1).
    assert res.json()["detail"]["message"] == "Road routes are not available right now. Try again later."
    assert wire.calls == []


# ── 3. The result of D4 ───────────────────────────────────────────────────────────────────────


def test_two_points_give_the_result_of_d4(flags: Any, raw: _Raw, wire: _Wire, logs: Any) -> None:
    """Done-when 2: a route between two points gives the result of D4. The call is one POST to the
    one host, with the key in `Authorization`, the points as `[lng, lat]` in the body, no
    elevation, a cap of 2 MiB and 15 s."""
    res = _post({"points": [A, B]})
    assert res.status_code == 200, res.text
    r = res.json()
    assert set(r) == {"distance_m", "duration_s", "line", "bbox", "legs", "steps", "provider", "at", "attribution"}
    assert (r["distance_m"], r["duration_s"]) == (4301, 603)
    assert route_line.decode(r["line"]) == _bengaluru_line()
    assert r["bbox"] == [77.58478, 12.95074, 77.60654, 12.9756]
    assert r["legs"] == [{"distance_m": 2150, "duration_s": 302}]
    assert r["steps"][0] == {"text": "Head south on MG Road", "road": "MG Road", "distance_m": 410, "duration_s": 61}
    assert r["steps"][-1]["road"] == "", "a road of `-` has no name"
    assert r["provider"] == "openrouteservice"
    assert r["at"] == "2026-12-13T10:00:00Z"
    # Done-when 13: the credit is the constant of the gateway, never the text of the provider.
    assert r["attribution"] == "Route by openrouteservice (HeiGIT), OpenStreetMap contributors"
    [call] = wire.calls
    assert call["method"] == "POST"
    assert call["url"] == "https://api.heigit.org/openrouteservice/v2/directions/driving-car/json"
    assert call["headers"]["Authorization"] == KEY
    assert call["json"]["coordinates"] == [[A["lng"], A["lat"]], [B["lng"], B["lat"]]]
    assert call["json"]["elevation"] is False and call["json"]["instructions"] is True
    assert set(call["json"]) == {"coordinates", "instructions", "instructions_format", "language", "units",
                                 "geometry", "elevation"}
    assert (call["max_bytes"], call["total_s"]) == (2 * 1024 * 1024, 15.0)
    # The day counts one lookup.
    assert raw.count(":maps:lookups:") == 1


def test_the_caps_of_the_adapter_pass_the_real_guard() -> None:
    """D5: the adapter asks for 2 MiB in 15 s. Each case fakes `request_https`, so this case gives
    the same numbers to the real check of the guard, which refuses a cap past its ceiling."""
    outbound_guard.check_caps(ors.MAX_ANSWER_BYTES, ors.TIMEOUT_S)
    assert ors.MAX_ANSWER_BYTES == 2 * 1024 * 1024 and ors.TIMEOUT_S == 15.0
    assert ors.url_for("car").startswith("https://") and ":" not in ors.url_for("car")[len("https://"):]


def test_three_stops_give_two_legs(flags: Any, raw: _Raw, wire: _Wire) -> None:
    wire.answer = _answer(200, _ors(_bengaluru_line(), legs=2))
    res = _post({"points": [A, B, C]})
    assert res.status_code == 200
    assert len(res.json()["legs"]) == 2
    assert len(wire.calls[0]["json"]["coordinates"]) == 3


@pytest.mark.parametrize(("profile", "sent"), [("car", "driving-car"), ("bike", "cycling-regular"), ("walk", "foot-walking")])
def test_each_profile_maps_to_its_profile_of_the_service(flags: Any, raw: _Raw, wire: _Wire, profile: str, sent: str) -> None:
    res = _post({"points": [A, B], "profile": profile})
    assert res.status_code == 200
    assert wire.calls[0]["url"].endswith(f"/v2/directions/{sent}/json")


def test_each_step_is_plain_text_and_at_most_200_steps(flags: Any, raw: _Raw, wire: _Wire) -> None:
    """D8: a step text and a road name are outside text. The gateway removes control characters,
    cuts each one to 200 characters, and keeps at most 200 steps."""
    many = [{"distance": 10, "duration": 2, "type": 6, "instruction": "Go\u0000 on‮" + "x" * 400,
             "name": "Ring\nRoad"} for _ in range(260)]
    wire.answer = _answer(200, _ors(_bengaluru_line(), steps=many))
    r = _post({"points": [A, B]}).json()
    assert len(r["steps"]) == 200
    assert "\u0000" not in r["steps"][0]["text"] and "\u202e" not in r["steps"][0]["text"]
    assert r["steps"][0]["text"].startswith("Go on x") and len(r["steps"][0]["text"]) == 200
    assert r["steps"][0]["road"] == "Ring Road"


# ── 4. The long line (done-when 3) ────────────────────────────────────────────────────────────


def _winding(km: float, step_m: float = 20.0, seed: int = 7) -> list[tuple[float, float]]:
    """A dense winding road from Bengaluru, as `(lng, lat)` at precision 5."""
    rnd = random.Random(seed)
    lat, lng, heading, turn = 12.97, 77.59, 0.3, 0.0
    out = [(lng, lat)]
    for _ in range(int(km * 1000 / step_m)):
        turn = max(-0.08, min(0.08, turn + rnd.uniform(-0.02, 0.02))) * 0.97
        heading += turn
        lat += step_m * math.cos(heading) / 110_540.0
        lng += step_m * math.sin(heading) / (111_320.0 * math.cos(math.radians(lat)))
        out.append((lng, lat))
    return route_line.decode(route_line.encode(out))


def _metres(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    """The distance from *p* to the segment *a*-*b*, in metres, on a flat plane."""
    kx = 111_320.0 * math.cos(math.radians(p[1]))
    ky = 110_540.0
    px, py = (p[0] - a[0]) * kx, (p[1] - a[1]) * ky
    dx, dy = (b[0] - a[0]) * kx, (b[1] - a[1]) * ky
    seg = dx * dx + dy * dy
    t = 0.0 if seg == 0 else max(0.0, min(1.0, (px * dx + py * dy) / seg))
    return math.hypot(px - t * dx, py - t * dy)


def _worst_gap(original: list[tuple[float, float]], kept: list[tuple[float, float]]) -> float:
    """The largest distance from a point of *original* to the kept line. Each kept point is a point
    of *original*, in order, so each original point checks only the segment around it."""
    j = 0
    worst = 0.0
    for p in original:
        if j + 1 < len(kept) and p == kept[j + 1]:
            j += 1
            continue
        if p == kept[j]:
            continue
        worst = max(worst, _metres(p, kept[j], kept[j + 1]))
    return worst


def test_a_long_line_fits_and_stays_within_50_m(flags: Any, raw: _Raw, wire: _Wire) -> None:
    """Done-when 3: the line of a long route fits in 16,000 characters, and each of its points is a
    point of the line of the provider. A dense winding road of 1,000 km fits at 50 m, so no point of
    the line of the provider is more than 50 m from the result."""
    road = _winding(1_000)
    assert len(route_line.encode(road)) > 100_000, "the test line is long"
    wire.answer = _answer(200, _ors(road))
    res = _post({"points": [{"lat": road[0][1], "lng": road[0][0]}, {"lat": road[-1][1], "lng": road[-1][0]}]})
    assert res.status_code == 200
    line = res.json()["line"]
    assert len(line) <= 16_000
    kept = route_line.decode(line)
    on_road = set(road)
    assert all(p in on_road for p in kept), "each point of the result is a point of the provider line"
    assert kept[0] == road[0] and kept[-1] == road[-1]
    assert _worst_gap(road, kept) <= 50.0 + 1.5


def test_a_fitted_line_is_a_valid_long_text_value() -> None:
    """D7: a route saves its line in a `longText` field. A line of 16,000 characters of the code
    (each one from `?` to `~`, so a backslash and a backtick too) passes the check of the field."""
    from acb_common.studio_fields import MAX_LONG_TEXT_CHARS, check_value, parse_field_spec

    road = _winding(1_400, step_m=20.0, seed=11)
    text, _tol = route_line.fit(road)
    assert 15_000 < len(text) <= route_line.MAX_LINE_CHARS < MAX_LONG_TEXT_CHARS
    field = parse_field_spec({"key": "route_line", "type": "longText", "label": "Route line"})
    assert check_value(field, text) == text
    odd = ("\\`~?" * 3_200)[: route_line.MAX_LINE_CHARS]
    assert check_value(field, odd) == odd


def test_a_longer_line_takes_a_larger_tolerance_and_still_fits(flags: Any) -> None:
    """D4: a road too long for 50 m keeps fewer points. Its points stay on the provider line."""
    road = _winding(2_500, step_m=40.0, seed=3)
    text, tol = route_line.fit(road)
    assert len(text) <= 16_000 and tol > 50.0
    on_road = set(road)
    assert all(p in on_road for p in route_line.decode(text))


def test_a_line_past_the_work_budget_keeps_every_kth_point() -> None:
    road = _winding(300)
    text, tol = route_line.fit(road, max_chars=4_000, budget=10)
    assert tol == math.inf and len(text) <= 4_000
    kept = route_line.decode(text)
    assert kept[0] == road[0] and kept[-1] == road[-1] and set(kept) <= set(road)


def test_the_codec_is_the_twin_of_the_page_codec() -> None:
    """D8: the vector of `requests.test.ts` (Google's example) decodes to the same `[lng, lat]`
    pairs in the gateway, and encodes back. A bad text raises, so half a line never draws."""
    vector = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
    page = (ROOT / "workbench/control_plane/src/lib/maps/requests.test.ts").read_text(encoding="utf-8")
    assert vector in page and "[-120.2, 38.5]" in page
    pts = route_line.decode(vector)
    assert pts == [(-120.2, 38.5), (-120.95, 40.7), (-126.453, 43.252)]
    assert route_line.encode(pts) == vector
    for bad in ("~~~", "_p~iF~ps|U_", "a b"):
        with pytest.raises(route_line.LineError):
            route_line.decode(bad)


# ── 5. The cache and the caps (done-when 4) ───────────────────────────────────────────────────


def test_the_second_call_hits_the_cache_and_spends_nothing(flags: Any, raw: _Raw, wire: _Wire) -> None:
    first = _post({"points": [A, B]})
    second = _post({"points": [A, B]})
    assert second.status_code == 200 and second.json() == first.json()
    assert len(wire.calls) == 1, "the second call made no lookup"
    assert raw.count(":maps:lookups:") == 1, "a cache hit spends no lookup of the day"
    assert raw.count(":door-rl:maps:route:") == 1, "a cache hit spends no call of the member cap"
    cache = [k for k in raw.data if ":maps-route:" in k]
    assert len(cache) == 1 and cache[0].startswith(f"cc:{ORG}:maps-route:")
    # Another profile is another route.
    _post({"points": [A, B], "profile": "walk"})
    assert len(wire.calls) == 2


def test_call_401_of_a_day_is_429_and_the_count_goes_back(flags: Any, raw: _Raw, wire: _Wire) -> None:
    """Done-when 4 and D5 (fix round 1): past 400 lookups of the org in a UTC day, the answer is
    429 `maps_daily_cap` with `Retry-After`, no lookup runs, and the count goes back to 400. One
    key serves every org with 2,000 a day, so no org may take more than a fifth of it.
    Mutation run on 2026-12-13: `ROUTE_DAY_CAP = 2_000` -> red."""
    assert maps_routes.ROUTE_DAY_CAP == 400
    day = f"cc:{ORG}:maps:lookups:2026-12-13"
    raw.data[day] = 399
    assert _post({"points": [A, B]}).status_code == 200
    res = _post({"points": [A, C]})
    assert res.status_code == 429 and _code(res) == "maps_daily_cap"
    assert int(res.headers["retry-after"]) == 14 * 3600
    assert len(wire.calls) == 1
    assert raw.data[day] == 400


def test_the_cap_of_the_member_refuses_past_20_a_minute(flags: Any, raw: _Raw, wire: _Wire, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(door_limiter.time, "time", lambda: 1_800_000_030.0)
    for i in range(20):
        assert _post({"points": [A, {"lat": 12.9 + i / 1000, "lng": 77.6}]}).status_code == 200
    res = _post({"points": [A, {"lat": 12.8, "lng": 77.6}]})
    assert res.status_code == 429 and _code(res) == "maps_busy"
    assert int(res.headers["retry-after"]) >= 1
    assert len(wire.calls) == 20


def test_a_flood_of_cache_hits_meets_the_call_cap_and_writes_no_audit(
        flags: Any, raw: _Raw, wire: _Wire, audits: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """D5: a cache hit spends no lookup, but it still counts against the call cap of `/maps`
    (`take_call`), so a loop of cache hits stops at 429. A cache hit and a refusal before the lookup
    cap write no audit row. Mutation run on 2026-12-13: drop the `take_call` of `route` -> red."""
    monkeypatch.setattr(maps_routes, "WINDOWS", (door_limiter.Window("minute", 60, 3),))
    monkeypatch.setattr(door_limiter.time, "time", lambda: 1_800_000_030.0)
    assert _post({"points": [A, B]}).status_code == 200
    assert len(audits) == 1
    assert _post({"points": [A, B]}).status_code == 200
    assert _post({"points": [A, {"lat": 51.5, "lng": -0.12}]}).status_code == 422
    res = _post({"points": [A, B]})
    assert res.status_code == 429 and _code(res) == "maps_busy"
    assert "routes" in res.json()["detail"]["message"]
    assert len(wire.calls) == 1
    assert len(audits) == 1, "a cache hit and an early refusal write no audit row"


@pytest.mark.parametrize("op", ["get", "pipeline"])
def test_a_redis_fault_fails_closed_with_503_and_no_lookup(flags: Any, raw: _Raw, wire: _Wire, op: str) -> None:
    raw.fail = {op}
    res = _post({"points": [A, B]})
    assert res.status_code == 503 and _code(res) == "store_busy"
    assert wire.calls == []


def test_a_fault_of_the_cache_write_still_gives_the_route(flags: Any, raw: _Raw, wire: _Wire) -> None:
    raw.fail = {"setex"}
    res = _post({"points": [A, B]})
    assert res.status_code == 200


# ── 6. The answers of the provider ────────────────────────────────────────────────────────────


def test_a_provider_429_is_busy_and_gives_the_count_back(flags: Any, raw: _Raw, wire: _Wire) -> None:
    wire.answer = _answer(429, {"error": "Rate Limit Exceeded"}, {"Retry-After": "42"})
    res = _post({"points": [A, B]})
    assert res.status_code == 429 and _code(res) == "maps_provider_busy"
    assert res.headers["retry-after"] == "42"
    assert raw.count(":maps:lookups:") == 0, "the count went back"


@pytest.mark.parametrize(("status", "code"), [
    (500, "maps_upstream"), (503, "maps_upstream"), (401, "maps_route_unavailable"), (403, "maps_route_unavailable"),
])
def test_a_provider_5xx_401_or_403_gives_the_count_back(flags: Any, raw: _Raw, wire: _Wire, status: int, code: str) -> None:
    """D5: a 5xx gets 502 `maps_upstream`. A 401 or a 403 (a refused key, or the day of the key is
    spent) gets 503 `maps_route_unavailable`, in words that are true for a key of all Metorite.
    Each gives the count of the day back."""
    wire.answer = _answer(status, {"error": "Quota exceeded"})
    res = _post({"points": [A, B]})
    assert (res.status_code, _code(res)) == ({500: 502, 503: 502}.get(status, 503), code)
    assert raw.count(":maps:lookups:") == 0
    words = {401: "Try again later.", 403: "Try again tomorrow."}.get(status)
    if words:
        assert res.json()["detail"]["message"] == f"Road routes are not available right now. {words}"
        assert "admin" not in res.text


# ── The guard of the one key, for the whole process (fix round 1) ─────────────────────────────


def test_the_key_guard_refuses_past_40_a_minute_with_no_call(
        flags: Any, raw: _Raw, wire: _Wire, clock: dict[str, float], monkeypatch: pytest.MonkeyPatch) -> None:
    """D5: the key takes 40 directions in any 60 seconds for all of Metorite. The guard of the
    process stops call 41 with 429 `maps_provider_busy` and no call, and gives the count back.
    Mutation run on 2026-12-13: drop the `_GUARD.take` of `lookup` -> red."""
    monkeypatch.setattr(maps_routes, "ROUTE_WINDOWS", (door_limiter.Window("minute", 60, 1_000),))
    monkeypatch.setattr(door_limiter.time, "time", lambda: 1_800_000_030.0)
    for i in range(ors.KEY_MINUTE_CAP):
        assert _post({"points": [A, {"lat": 12.9 + i / 1000, "lng": 77.6}]}).status_code == 200
    res = _post({"points": [A, {"lat": 12.8, "lng": 77.6}]})
    assert res.status_code == 429 and _code(res) == "maps_provider_busy"
    assert 1 <= int(res.headers["retry-after"]) <= 60
    assert len(wire.calls) == 40
    assert raw.count(":maps:lookups:") == 40, "the refused call gave its count back"
    clock["t"] += 61
    assert _post({"points": [A, {"lat": 12.8, "lng": 77.6}]}).status_code == 200
    assert len(wire.calls) == 41


def test_the_key_guard_stops_the_day_a_little_under_the_plan(
        flags: Any, raw: _Raw, wire: _Wire, clock: dict[str, float]) -> None:
    """D5: past 1,900 calls of the process in a UTC day, the answer is 429 `maps_provider_busy`
    in the words of a spent day, with no call, until the next UTC day."""
    guard = ors.key_guard()
    guard.take(clock["t"])
    guard.day_count = ors.KEY_DAY_CAP
    res = _post({"points": [A, B]})
    assert res.status_code == 429 and _code(res) == "maps_provider_busy"
    assert res.json()["detail"]["message"] == "Road routes are used up for today. Try again tomorrow."
    assert int(res.headers["retry-after"]) == 14 * 3600
    assert wire.calls == []
    clock["t"] += 14 * 3600 + 1
    assert _post({"points": [A, B]}).status_code == 200


def test_a_403_opens_the_breaker_until_the_next_utc_day(
        flags: Any, raw: _Raw, wire: _Wire, clock: dict[str, float]) -> None:
    """D5: a 403 of the service is the spent day of the key. The breaker stops every call of the
    process until the next UTC day, so no org keeps calling a key that answers 403.
    Mutation run on 2026-12-13: make `trip` open nothing -> red."""
    wire.answer = _answer(403, {"error": "Quota exceeded"})
    assert _post({"points": [A, B]}).status_code == 503
    wire.answer = _answer(200, _ors(_bengaluru_line()))
    clock["t"] += 3 * 3600
    res = _post({"points": [A, C]})
    assert res.status_code == 503 and _code(res) == "maps_route_unavailable"
    assert res.json()["detail"]["message"] == "Road routes are not available right now. Try again tomorrow."
    assert len(wire.calls) == 1, "no call while the breaker is open"
    assert raw.count(":maps:lookups:") == 0
    clock["t"] += 11 * 3600 + 1
    assert _post({"points": [A, C]}).status_code == 200
    assert len(wire.calls) == 2


def test_a_401_opens_the_breaker_for_15_minutes(
        flags: Any, raw: _Raw, wire: _Wire, clock: dict[str, float]) -> None:
    wire.answer = _answer(401, {"error": "Access denied"})
    assert _post({"points": [A, B]}).status_code == 503
    wire.answer = _answer(200, _ors(_bengaluru_line()))
    clock["t"] += 14 * 60
    res = _post({"points": [A, C]})
    assert res.status_code == 503 and res.json()["detail"]["message"].endswith("Try again later.")
    assert len(wire.calls) == 1
    clock["t"] += 61
    assert _post({"points": [A, C]}).status_code == 200
    assert len(wire.calls) == 2


@pytest.mark.parametrize("fault", [httpx.ConnectError("boom"), outbound_guard.OutboundRefused("api.heigit.org", "timeout")])
def test_a_transport_fault_or_a_timeout_is_502_and_gives_the_count_back(flags: Any, raw: _Raw, wire: _Wire, fault: BaseException) -> None:
    wire.answer = fault
    res = _post({"points": [A, B]})
    assert res.status_code == 502 and _code(res) == "maps_upstream"
    assert raw.count(":maps:lookups:") == 0


@pytest.mark.parametrize(("status", "code_num", "want"), [
    (404, 2010, "no_route"), (404, 2009, "no_route"), (400, 2004, "route_too_long"),
])
def test_a_provider_code_maps_by_number_and_keeps_the_count(flags: Any, raw: _Raw, wire: _Wire, status: int, code_num: int, want: str) -> None:
    """D3: the codes 2009 and 2010 are `no_route`, and 2004 is `route_too_long`, read by number.
    The provider did the lookup, so the count stays."""
    wire.answer = _answer(status, {"error": {"code": code_num, "message": ERROR_TEXT}, "info": {}})
    res = _post({"points": [A, B]})
    assert res.status_code == 422 and _code(res) == want
    assert raw.count(":maps:lookups:") == 1


@pytest.mark.parametrize(("answer", "status", "code"), [
    (_answer(413, b"too large"), 422, "route_too_long"),
    (_answer(200, b"{}", cut=True), 422, "route_too_long"),
    (_answer(200, b"<html>not json</html>"), 502, "maps_upstream"),
    (_answer(200, {"routes": []}), 502, "maps_upstream"),
    (_answer(200, {"routes": [{"geometry": "~~~"}]}), 502, "maps_upstream"),
    (_answer(400, {"error": {"code": 2003, "message": "bad"}}), 502, "maps_upstream"),
])
def test_each_other_answer_has_its_code(flags: Any, raw: _Raw, wire: _Wire, answer: Any, status: int, code: str) -> None:
    wire.answer = answer
    res = _post({"points": [A, B]})
    assert res.status_code == status and _code(res) == code
    assert raw.data.get(f"cc:{ORG}:maps:lookups:2026-12-13") == 1, "the provider answered, so the count stays"


# ── 7. No coordinate and no key in a log, an audit row or an answer (done-when 5) ─────────────


def test_no_log_and_no_answer_holds_a_coordinate_the_key_or_the_error_text(flags: Any, raw: _Raw, wire: _Wire, logs: Any) -> None:
    log, audits = logs
    answers = [_post({"points": [A, B]})]
    wire.answer = _answer(404, {"error": {"code": 2010, "message": ERROR_TEXT}})
    answers.append(_post({"points": [A, C]}))
    wire.answer = _answer(500, ERROR_TEXT.encode())
    answers.append(_post({"points": [B, C]}))
    wire.answer = outbound_guard.OutboundRefused("api.heigit.org", "timeout")
    answers.append(_post({"points": [C, A]}))
    flags(key="")
    answers.append(_post({"points": [A, B, C]}))
    seen = log.text() + json.dumps([dict(a.payload, actor=a.actor, action=a.action, target=a.target) for a in audits])
    refusals = " ".join(a.text for a in answers[1:])
    for secret in (KEY, "77.60", "77.58", "77.61", "12.97", "12.95", "12.93", "routable point"):
        assert secret not in seen, secret
        assert secret not in refusals, secret
    assert KEY not in answers[0].text
    # The audit holds counts and codes only.
    assert [a.payload for a in audits] == [
        {"points": 2, "profile": "car", "code": "ok"},
        {"points": 2, "profile": "car", "code": "no_route"},
        {"points": 2, "profile": "car", "code": "maps_upstream"},
        {"points": 2, "profile": "car", "code": "maps_upstream"},
    ]
    assert {a.organization_id for a in audits} == {ORG}
    assert any(event == "maps.route_status" and kw == {"status": 404} for _, event, kw in log.lines)
