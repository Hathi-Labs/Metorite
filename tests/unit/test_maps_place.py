"""STU-MAPS MAPS-3a (task 6251) — a place name or a PIN code to a point, ``POST /maps/place``.

Spec: ``project-docs/specs/ai_studio_rows/STU-MAPS.md``, MAPS-3a D1 to D4, done-when 1 to 4.
Code: ``gateway/routes/maps.py`` (``place``), ``gateway/maps/places.py`` and the readers
``named_cities`` and ``other_names`` of ``gateway/places_data``.

The table is the real one of the gateway. Redis is an in-memory fake behind ``tenant_redis``.
Each case blocks every socket and the lookup count of the day, so a case that uses one is red.
The route runs no SQL, so no R8 twin exists.

Mutations run on 2026-12-22, each one turned a named case red:

* ``place`` drops its flag check -> ``test_an_org_off_the_flag_gets_the_one_404_and_touches_nothing``.
* ``place`` drops ``take_call`` -> ``test_past_the_call_cap_is_429``.
* ``place`` logs the query -> ``test_no_log_and_no_audit_holds_the_query_or_a_coordinate``.
* ``lookup`` keeps the largest city only -> ``test_a_name_of_several_places_gives_each_one``.
* ``lookup`` ignores a part that it does not know -> ``test_an_unknown_name_gives_no_match_and_never_a_guess``.
* ``FAR_LARGER`` becomes 1,000 or 1 -> ``test_a_far_larger_city_outside_india_is_offered_beside_india``.
* ``longer_names`` gives nothing -> ``test_the_longer_city_names_that_hold_the_name``.
* ``lookup`` says ``exact`` for a prefix -> ``test_the_start_of_a_name_is_an_offer_and_not_exact``.
"""

from __future__ import annotations

import json
import socket
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import door_limiter, get_settings, tenant_redis
from acb_common.tenant_redis import TenantRedis
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway import outbound_guard
from gateway import places_data as pd
from gateway.connections import api_egress
from gateway.maps import places, process_cap
from gateway.routes import maps as maps_routes
from redis.exceptions import ConnectionError as RedisConnectionError

ORG = "org-a"
ANA = "ana@alpha.example"
NOW = datetime(2026, 12, 22, 10, 0, 0, tzinfo=UTC)
KEYS = {"lat", "lng", "label", "road", "area", "city", "state", "postcode", "country", "kind",
        "provider", "at", "approximate", "attribution"}


class _Raw:
    """An in-memory Redis for the pipeline of ``door_limiter``. It keeps each raw key."""

    def __init__(self) -> None:
        self.data: dict[str, int] = {}
        self.down = False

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
                if owner.down:
                    raise RedisConnectionError("down")
                out: list[Any] = []
                for op, k in self.ops:
                    if op == "incr":
                        owner.data[k] = owner.data.get(k, 0) + 1
                    out.append(owner.data[k] if op == "incr" else True)
                return out

        return _P()


@pytest.fixture(autouse=True)
def raw(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The flags on, a fake Redis, a fresh process budget, and no way out of the process."""
    store = _Raw()
    process_cap.reset()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(store))
    s = get_settings()
    for name, value in (("maps_place_orgs", ORG), ("maps_orgs", ORG), ("crm_map_orgs", "")):
        monkeypatch.setattr(s, name, value, raising=False)

    async def _never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a table answer calls no host and spends no lookup of the day")

    def _no_socket(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a table answer opens no socket")

    monkeypatch.setattr(outbound_guard, "request_https", _never)
    monkeypatch.setattr(api_egress, "spend_day", _never)
    monkeypatch.setattr(socket.socket, "connect", _no_socket)
    monkeypatch.setattr(maps_routes, "_now", lambda: NOW)
    yield store
    process_cap.reset()


@pytest.fixture
def audits(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    import acb_audit

    seen: list[Any] = []
    monkeypatch.setattr(acb_audit, "record", seen.append)
    return seen


def _client(org: str | None = ORG) -> TestClient:
    app = FastAPI()
    app.include_router(maps_routes.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=ANA, role=UserRole.EMPLOYEE, organization_id=org,
        access=build_access([], roles=["member"]))
    return TestClient(app)


def _post(body: Any, org: str | None = ORG) -> httpx.Response:
    content = body if isinstance(body, bytes) else json.dumps(body).encode()
    return _client(org).post("/maps/place", content=content, headers={"Content-Type": "application/json"})


def _ask(q: str) -> dict[str, Any]:
    res = _post({"q": q})
    assert res.status_code == 200, res.text
    answer = res.json()
    assert set(answer) == {"matches", "exact", "country_named", "names", "longer"}
    assert len(answer["matches"]) <= places.MAX_MATCHES
    for m in answer["matches"]:
        assert set(m) == KEYS and m["provider"] == "table" and m["road"] is None
        assert m["attribution"] == "Places: GeoNames (CC BY 4.0)" and m["at"] == "2026-12-22T10:00:00Z"
        assert m["kind"] in ("pin", "city", "district") and m["approximate"] is (m["kind"] != "pin")
    return answer


def _labels(q: str) -> list[str]:
    return [m["label"] for m in _ask(q)["matches"]]


# ── 1. The flag ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("off", ["maps_place_orgs", "maps_orgs"])
def test_an_org_off_the_flag_gets_the_one_404_and_touches_nothing(raw, monkeypatch, off) -> None:
    monkeypatch.setattr(get_settings(), off, "", raising=False)
    for body in ({"q": "Pune"}, {"q": ""}, b"not json"):
        res = _post(body)
        assert res.status_code == 404 and res.json() == maps_routes.NOT_FOUND
    assert raw.data == {}


def test_a_session_with_no_org_is_off() -> None:
    assert _post({"q": "Pune"}, org=None).status_code == 404


# ── 2. The table ────────────────────────────────────────────────────────────


def test_a_pin_with_its_own_point_gives_one_pin_match() -> None:
    (m,) = _ask("560066")["matches"]
    assert (m["kind"], m["approximate"], m["lat"], m["lng"]) == ("pin", False, 12.9716, 77.7473)
    assert (m["city"], m["area"], m["state"], m["postcode"], m["country"]) == (
        "Bengaluru", "Bengaluru Urban", "Karnataka", "560066", "IN")
    assert m["label"] == "560066, Bengaluru, Karnataka"
    assert _ask("560 066")["matches"][0]["postcode"] == "560066"


def test_a_pin_with_no_point_of_its_own_is_approximate() -> None:
    (m,) = _ask("781001")["matches"]
    assert m["approximate"] is True and m["kind"] == "district" and m["city"] is None
    pin = next(p for p in pd.pins().values() if not p.exact and p.city)
    (m,) = _ask(pin.pin)["matches"]
    assert m["approximate"] is True and m["kind"] == "city"


def test_an_old_city_name_gives_the_city_of_the_new_name() -> None:
    answer = _ask("Bangalore")
    assert [m["label"] for m in answer["matches"]] == ["Bengaluru, Karnataka"]
    assert set(answer["names"]) == {"bangalore", "bengaluru"}
    assert set(_ask("Bengaluru")["names"]) == {"bangalore", "bengaluru"}


@pytest.mark.parametrize("q", ["Pune", "pune ", "Pune, Maharashtra", "Pune, MH", "Pune (Maharashtra)",
                               "Pune Maharashtra", "Pune, India", "Pune, Maharashtra, India", "PUNE"])
def test_a_city_with_or_without_its_state_gives_the_city(q: str) -> None:
    answer = _ask(q)
    assert [m["label"] for m in answer["matches"]] == ["Pune, Maharashtra"] and answer["exact"] is True


def test_a_name_of_several_places_gives_each_one() -> None:
    assert _labels("Aurangabad") == ["Aurangabad, Maharashtra", "Aurangabad, Bihar"]
    assert _labels("Aurangabad, Bihar") == ["Aurangabad, Bihar"]
    # Two towns of one state have one label, and the answer still holds both.
    assert _labels("Udaipur, Rajasthan") == ["Udaipur, Rajasthan"] * 2


def test_india_answers_first_and_a_country_in_the_query_opens_the_rest() -> None:
    assert _labels("Hyderabad") == ["Hyderabad, Telangana"]
    assert _labels("Hyderabad, Pakistan") == ["Hyderabad, PK"]
    home, away = _ask("Whitefield"), _ask("Whitefield, GB")
    assert [m["country"] for m in home["matches"]] == ["GB"] and home["country_named"] is False
    assert [m["label"] for m in away["matches"]] == ["Whitefield, GB"] and away["country_named"] is True
    # A bare code is a state of India first, and then a country.
    assert _labels("Salem, TN") == ["Salem, Tamil Nadu"] and _labels("Tunis, TN") == ["Tunis, TN"]


def test_a_far_larger_city_outside_india_is_offered_beside_india() -> None:
    """Fix round 1. "Dhaka" is a town of Bihar with 42,063 people, and the capital of Bangladesh."""
    assert _labels("Dhaka") == ["Dhaka, BD", "Dhaka, Bihar"] and _ask("Dhaka")["country_named"] is False
    assert _labels("Dhaka, Bihar") == ["Dhaka, Bihar"] and _labels("Dhaka, Bangladesh") == ["Dhaka, BD"]
    assert _labels("Wellington") == ["Wellington, NZ", "Wellington, Tamil Nadu"]
    # A smaller one, and one that is less than 10 times larger, stay behind India.
    assert _labels("Hyderabad") == ["Hyderabad, Telangana"] and _labels("Salem") == ["Salem, Tamil Nadu"]
    assert _labels("Bharatpur") == ["Bharatpur, Rajasthan"]


def test_the_longer_city_names_that_hold_the_name() -> None:
    """Fix round 1. "New Delhi" is the same state as "Delhi", so it is no other place."""
    assert _ask("Mumbai")["longer"] == _ask("Bombay")["longer"] == ["navi mumbai"]
    assert _ask("Delhi")["longer"] == ["delhi cantonment"]
    assert _ask("Pune")["longer"] == _ask("Navi Mumbai")["longer"] == _ask("560066")["longer"] == []


@pytest.mark.parametrize("q", [
    "Atlantis Nagar", "999999", "Koramangala, Bengaluru", "MG Road, Pune", "Pune, Karnataka",
    "Pune, France", "Pune, Oregon", "560066, Mumbai", "Goa", "Kerala", "in", ", ,", "पुणे",
])
def test_an_unknown_name_gives_no_match_and_never_a_guess(q: str) -> None:
    assert _ask(q)["matches"] == []


def test_the_start_of_a_name_is_an_offer_and_not_exact() -> None:
    answer = _ask("Thiruvananthap")
    assert answer["exact"] is False
    assert [m["label"] for m in answer["matches"]] == ["Thiruvananthapuram, Kerala"]
    assert len(_ask("Ram")["matches"]) == places.MAX_MATCHES
    assert _labels("Vada, Gujarat") and all(x.endswith("Gujarat") for x in _labels("Vada, Gujarat"))


def test_each_label_that_names_one_place_gives_that_place_back() -> None:
    """The model passes a label of ``map_place`` as a place. Mutation: a label that the
    grammar does not read -> red."""
    sample = [*list(pd.pins().values())[::900]]
    for pin in sample:
        label = places.lookup(pin.pin, NOW).matches[0]["label"]
        (again,) = places.lookup(label, NOW).matches
        assert again["postcode"] == pin.pin, label
    for city in [c for c in pd.cities() if c.country_code == pd.INDIA][::40]:
        label = places.lookup(f"{city.ascii_name}, {pd.STATE_NAME[city.state_code]}", NOW).matches[0]["label"]
        assert any(m["label"] == label for m in places.lookup(label, NOW).matches), label


def test_each_pin_of_the_table_resolves_from_its_own_label() -> None:
    """Fix round 2. 142 labels hold a mark that the query splits on, such as "174001, Bilaspur (HP), Himachal
    Pradesh". Mutation: compare a part with the whole district only -> red."""
    labels = {p.pin: places._pin_match(p, NOW)["label"] for p in pd.pins().values()}
    assert sum("(" in label for label in labels.values()) == 142
    bad = [label for pin, label in labels.items()
           if [m["postcode"] for m in places.lookup(label, NOW).matches] != [pin]]
    assert bad == []
    assert _labels("174001, Bilaspur (CGH), Chhattisgarh") == []


# ── 3. The grammar and the caps ─────────────────────────────────────────────


@pytest.mark.parametrize("body", [
    b"not json", b"[]", {"q": ""}, {"q": "   "}, {"q": "x" * 201}, {"q": "Pune\nMumbai"}, {"q": "Pu\u0000ne"},
    b'{"q": "\\ud800"}', {"q": 560066}, {"q": None}, {}, {"q": "Pune", "org": "org-b"}, {"q": "Pune", "pad": "x" * 5000},
])
def test_a_body_outside_the_grammar_gets_400(raw, body) -> None:
    res = _post(body)
    assert res.status_code == 400 and res.json()["detail"]["code"] == "bad_map_request"
    assert raw.data == {}


def test_past_the_call_cap_is_429(monkeypatch) -> None:
    monkeypatch.setattr(maps_routes, "WINDOWS", (door_limiter.Window("minute", 60, 2),))
    # One fixed time, so the three calls fall in one window of a minute.
    monkeypatch.setattr(door_limiter.time, "time", lambda: 1_800_000_030.0)
    assert [_post({"q": "Pune"}).status_code for _ in range(3)] == [200, 200, 429]
    res = _post({"q": "Pune"})
    assert res.json()["detail"]["code"] == "maps_busy" and int(res.headers["retry-after"]) > 0


def test_a_redis_fault_is_503(raw) -> None:
    raw.down = True
    res = _post({"q": "Pune"})
    assert res.status_code == 503 and res.json()["detail"]["code"] == "store_busy"


def test_each_key_has_the_prefix_of_the_org_and_no_text_of_the_query(raw) -> None:
    _ask("Aurangabad")
    assert raw.data and all(k.startswith(f"{tenant_redis.KEY_ROOT}:{ORG}:door-rl:maps:") for k in raw.data)
    assert not any("aurangabad" in k.lower() or ":lookups:" in k for k in raw.data)


# ── 4. The logs and the audit ───────────────────────────────────────────────


def test_no_log_and_no_audit_holds_the_query_or_a_coordinate(raw, audits, caplog, capsys) -> None:
    import logging

    caplog.set_level(logging.DEBUG)
    for q in ("560066", "Aurangabad", "Zzyzxpur", "Whitefield, GB", "Thiruvananthap"):
        _ask(q)
    _post({"q": "Zzyzxpur" * 40})
    raw.down = True
    _post({"q": "Zzyzxpur"})
    out = capsys.readouterr()
    logged = (caplog.text + out.out + out.err).lower()
    assert "maps.place" in logged, "the case reads the real log"
    for text in ("560066", "aurangabad", "zzyzxpur", "whitefield", "thiruvananthap", "12.97", "77.74", "53.5"):
        assert text not in logged, text
    assert audits == []


def test_the_credit_and_the_label_hold_no_text_of_the_query() -> None:
    """The label is the name of the table, so a query never comes back as the name of a point."""
    (m,) = _ask("bAnGaLoRe")["matches"]
    assert "bangalore" not in json.dumps(m).lower()
