"""R8 — the points that the chat map reads (STU-MAPS MAPS-1b-i, task 6256, done-when 10).

Spec: ``project-docs/specs/ai_studio_rows/STU-MAPS.md``, MAPS-1b D1a. Code:
``routes/crm/map_points.py`` (``GET /crm/map/points``) and
``acb_skills/map_tools.py`` (``show_map`` with ``source``).

What this proves against a REAL Postgres, as the NON-privileged role under FORCE
RLS, through the real ``/crm`` router, with two organizations:

1. The read gives the points of the named records of the org of the session. A
   deal takes the point of its company, as on the Map layout.
2. An id of the other org, an id that does not exist and an id with no point give
   ONE count, ``not_on_map``. The answer never names one of them.
3. Off ``MAPS_ORGS``, or with the places off, the route is a 404
   ``map_points_off``. A bad id or a bad entity is a 422.
4. ``show_map`` reads through the route as the member of the run, and its card
   holds the points of its own org only.

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlencode

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_crm_places_r8 import _flag as _places_flag
from tests.unit.test_crm_places_r8 import _lead, _ok, pl  # noqa: F401
from tests.unit.test_crm_product_r8 import _call, _member
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

PUNE, BENGALURU = "411001", "560066"
GHOST = "eeeeeeee-5555-4555-8555-555555555555"


def _maps_flag(monkeypatch: pytest.MonkeyPatch, orgs: str) -> None:
    monkeypatch.setattr(get_settings(), "maps_orgs", orgs, raising=False)


@pytest.fixture
def mp(pl, monkeypatch):
    """The places fixture of 11a, with the map of the chat on for both orgs."""
    _maps_flag(monkeypatch, "*")
    return pl


def _path(entity: str, ids: list[str]) -> str:
    return "/crm/map/points?" + urlencode({"entity": entity, "ids": ",".join(ids)})


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_map_tools_r8.py" in r8_lists.must_run()


# ── 1 and 2. The points of the org of the session ───────────────────────────


async def test_r8_the_read_gives_the_named_points_of_the_own_org_only(mp, app_engine) -> None:
    a_pune = await _lead(mp, mp.org_a, "Asha Pune", {"pin": PUNE})
    a_none = await _lead(mp, mp.org_a, "Nobody", None)
    # A placed lead of the same org that the call does not name stays out.
    a_other = await _lead(mp, mp.org_a, "Meera Blr", {"pin": BENGALURU})
    b_blr = await _lead(mp, mp.org_b, "Ravi Blr", {"pin": BENGALURU})
    asked = [a_pune["id"], a_none["id"], b_blr["id"], GHOST]
    body = await _ok(mp, mp.org_a, "GET", _path("leads", asked))
    assert [p["id"] for p in body["points"]] == [a_pune["id"]]
    assert a_other["id"] not in json.dumps(body)
    assert body["asked"] == 4 and body["not_on_map"] == 3
    point = body["points"][0]
    assert point["precision"] == "pin" and point["name"] == "Asha Pune"
    assert isinstance(point["lat"], float) and isinstance(point["lng"], float)
    text = json.dumps(body)
    assert b_blr["id"] not in text and GHOST not in text and "Nobody" not in text
    # The other org reads its own point, and none of org A.
    other = await _ok(mp, mp.org_b, "GET", _path("leads", asked))
    assert [p["id"] for p in other["points"]] == [b_blr["id"]] and other["not_on_map"] == 3
    # A call that names only the lead of the other org reads nothing of it.
    only_b = await _ok(mp, mp.org_a, "GET", _path("leads", [b_blr["id"]]))
    assert only_b["points"] == [] and only_b["not_on_map"] == 1


async def test_r8_a_deal_takes_the_point_of_its_company(mp, app_engine) -> None:
    company = await _ok(mp, mp.org_a, "POST", "/crm/organizations",
                        {"name": "Kaveri Foods", "place": {"pin": BENGALURU}}, code=201)
    deal = await _ok(mp, mp.org_a, "POST", "/crm/deals",
                     {"name": "Kaveri order", "company_id": company["id"]}, code=201)
    body = await _ok(mp, mp.org_a, "GET", _path("deals", [deal["id"]]))
    assert [p["id"] for p in body["points"]] == [deal["id"]]
    assert body["points"][0]["from"] == "company"
    # Fix round 1 (P2-6): the stage of the deal, so the card gives the pin the hue of its stage.
    assert body["points"][0]["status_name"] == "Open"
    assert body["points"][0]["status_color"]


async def test_r8_a_mirror_crm_names_itself(mp, app_engine) -> None:
    """Fix round 1 (P2-7): a Mirror CRM answers 404 ``map_points_mirror``, never the bare
    404 that the chat reads as a CRM that is off."""
    from sqlalchemy import text

    lead = await _lead(mp, mp.org_a, "Asha Pune", {"pin": PUNE})
    with mp.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = CAST(:o AS uuid)"),
                  {"o": mp.org_a})
    res = await _call(mp, _member(mp.org_a), "GET", _path("leads", [lead["id"]]))
    assert res.status_code == 404 and res.json()["detail"]["code"] == "map_points_mirror"


# ── 3. The gates and the grammar ────────────────────────────────────────────


async def test_r8_off_either_flag_the_read_is_a_404(mp, app_engine, monkeypatch) -> None:
    lead = await _lead(mp, mp.org_a, "Asha Pune", {"pin": PUNE})
    _maps_flag(monkeypatch, "")
    res = await _call(mp, _member(mp.org_a), "GET", _path("leads", [lead["id"]]))
    assert res.status_code == 404 and res.json()["detail"]["code"] == "map_points_off"
    _maps_flag(monkeypatch, "*")
    _places_flag(monkeypatch, "")
    res = await _call(mp, _member(mp.org_a), "GET", _path("leads", [lead["id"]]))
    assert res.status_code == 404 and res.json()["detail"]["code"] == "map_points_off"


async def test_r8_a_rank_is_given_only_on_crm_map_orgs(mp, app_engine, monkeypatch) -> None:
    """CRX 11d-d: off ``CRM_MAP_ORGS`` the answer equals main, and no rank query runs."""
    from gateway.routes.crm import map_points

    lead = await _lead(mp, mp.org_a, "Asha Pune", {"pin": PUNE})
    with mp.admin_engine.begin() as c:
        from sqlalchemy import text

        c.execute(text("UPDATE crm_leads SET owner_email = 'asha@example.test', lead_source = 'Web' "
                       "WHERE id = CAST(:i AS uuid)"), {"i": lead["id"]})
    # Off: a rank query would fail, so a green answer shows that none ran.
    monkeypatch.setattr(get_settings(), "crm_map_orgs", "", raising=False)
    owner_sql, source_sql = map_points._OWNER_RANKS_SQL, map_points._SOURCE_RANKS_SQL
    monkeypatch.setattr(map_points, "_OWNER_RANKS_SQL", "SELECT nonsense FROM nowhere")
    monkeypatch.setattr(map_points, "_SOURCE_RANKS_SQL", "SELECT nonsense FROM nowhere")
    off = (await _ok(mp, mp.org_a, "GET", _path("leads", [lead["id"]])))["points"][0]
    assert "owner_rank" not in off and "source_rank" not in off
    assert off["owner"] == "asha@example.test" and off["lead_source"] == "Web"
    monkeypatch.setattr(map_points, "_OWNER_RANKS_SQL", owner_sql)
    monkeypatch.setattr(map_points, "_SOURCE_RANKS_SQL", source_sql)
    monkeypatch.setattr(get_settings(), "crm_map_orgs", "*", raising=False)
    on = (await _ok(mp, mp.org_a, "GET", _path("leads", [lead["id"]])))["points"][0]
    assert isinstance(on["owner_rank"], int) and isinstance(on["source_rank"], int)


@pytest.mark.parametrize("path", [
    "/crm/map/points?entity=leads&ids=not-an-id",
    "/crm/map/points?entity=tickets&ids=" + GHOST,
    "/crm/map/points?entity=leads&ids=",
    "/crm/map/points?entity=leads&ids=" + ",".join(
        f"{i:08x}-1111-4111-8111-111111111111" for i in range(201)),
])
async def test_r8_a_bad_ask_is_a_422(mp, app_engine, path) -> None:
    res = await _call(mp, _member(mp.org_a), "GET", path)
    assert res.status_code == 422, res.text


# ── 4. The tool, through the route, as the member ───────────────────────────


async def test_r8_the_tool_reads_as_the_member_and_draws_its_own_org(mp, app_engine,
                                                                     monkeypatch) -> None:
    import asyncio
    from urllib.parse import parse_qs, urlparse

    from acb_skills import crm_tools
    from acb_skills import map_tools as mt
    from orchestrator import executor

    a_pune = await _lead(mp, mp.org_a, "Asha Pune", {"pin": PUNE})
    b_blr = await _lead(mp, mp.org_b, "Ravi Blr", {"pin": BENGALURU})
    member = _member(mp.org_a)
    sent: list[str] = []

    async def through_router(path: str, params: dict[str, Any] | None = None,
                             timeout: float = 30.0) -> Any:
        # The route of the one CRM client, sent through the real router as the member
        # of the run. The test binds no org: the router takes it from the member.
        url = f"{path}?{urlencode(params or {})}"
        sent.append(url)
        return crm_tools._answer_of(await _call(mp, member, "GET", url), path, "GET")

    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    monkeypatch.setattr(crm_tools, "_get", through_router)
    monkeypatch.setattr(executor, "resolve_run_queue", lambda key=None: queue)
    text = await mt.show_map(source=json.dumps(
        {"entity": "leads", "ids": [a_pune["id"], b_blr["id"]]}))
    assert text.startswith("Map shown"), text
    (url,) = sent
    assert set(parse_qs(urlparse(url).query)) == {"entity", "ids"}
    card = queue.get_nowait()["value"]
    assert [m["id"] for m in card["markers"]] == [a_pune["id"]]
    assert card["not_on_map"] == 1
