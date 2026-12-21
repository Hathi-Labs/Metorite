"""R8 — the points of the Map layout (CRX rung 11d, task 6243).

Spec: ``project-docs/specs/crm_complete.md`` §18, slice 11d. Code:
``routes/crm/map_points.py``, the flag in ``flags.py`` and the ``map`` fact of
``GET /crm/mode`` in ``settings.py``.

What this proves against a REAL Postgres, as the NON-privileged role under FORCE
RLS, through the real ``/crm`` router, with two organizations:

1. ``GET /crm/mode`` says ``map`` only on ``CRM_MAP_ORGS`` AND ``CRM_PLACES_ORGS``.
2. The map holds the same records as the list for two different filters: the
   points and the "no place" records together are the list.
3. Org B never sees a record of org A, on the map or in a bubble.
4. Past the limit, the answer holds bubbles. The counts of the bubbles add up to
   the count of the list with the same filters and the same view.
5. Two currencies are never added: a bubble keeps a total for each.
6. A deal takes the point of its company, else of its primary contact.
7. The chip "N have no place" counts the records with no point, and the press
   lists them.
8. Off the flag, or with the places off, each route is a 404.
9. A box that is not four numbers is a 422.

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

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

PUNE, BENGALURU, DELHI = "411001", "560066", "110001"


def _map_flag(monkeypatch: pytest.MonkeyPatch, orgs: str) -> None:
    monkeypatch.setattr(get_settings(), "crm_map_orgs", orgs, raising=False)


@pytest.fixture
def mp(pl, monkeypatch):
    """The places fixture of 11a, with the Map layout on for both orgs."""
    _map_flag(monkeypatch, "*")
    return pl


def _ids(rows: list[dict]) -> set[str]:
    return {str(r["id"]) for r in rows}


async def _list_ids(p: Any, org: str, entity: str, query: str = "") -> set[str]:
    body = await _ok(p, org, "GET", f"/crm/{entity}?page_size=100{query}")
    assert body["total"] == len(body["rows"]), "the fixture holds one page"
    return _ids(body["rows"])


async def _map(p: Any, org: str, entity: str, query: str = "") -> dict:
    return await _ok(p, org, "GET", f"/crm/map/{entity}{query}")


async def _seed_leads(p: Any, org: str, prefix: str = "") -> dict[str, dict]:
    """Five leads: three placed (Pune, Bengaluru twice), one in Delhi, one with no place."""
    made = {}
    for name, place in (
        ("Asha Pune", {"pin": PUNE}), ("Ravi Blr", {"pin": BENGALURU}),
        ("Meera Blr", {"city": "Bengaluru", "state_name": "Karnataka", "country_code": "IN"}),
        ("Dev Delhi", {"pin": DELHI}), ("Nobody", None),
    ):
        made[name] = await _lead(p, org, prefix + name, place)
    return made


# ── Static ──────────────────────────────────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_map_points_r8.py" in r8_lists.must_run()


# ── 1. The mode ─────────────────────────────────────────────────────────────


async def test_r8_the_mode_says_map_only_on_both_flags(mp, app_engine, monkeypatch) -> None:
    assert (await _ok(mp, mp.org_a, "GET", "/crm/mode")).get("map") is True
    _places_flag(monkeypatch, "")
    assert "map" not in await _ok(mp, mp.org_a, "GET", "/crm/mode")
    _places_flag(monkeypatch, "*")
    _map_flag(monkeypatch, "")
    assert "map" not in await _ok(mp, mp.org_a, "GET", "/crm/mode")


# ── 2. The same records as the list ─────────────────────────────────────────


@pytest.mark.parametrize("filters", ["", "q=Blr", "place.state=Karnataka", "q=zzz"])
async def test_r8_the_map_holds_the_records_of_the_list(mp, app_engine, filters) -> None:
    await _seed_leads(mp, mp.org_a)
    listed = await _list_ids(mp, mp.org_a, "leads", f"&{filters}" if filters else "")
    mapped = await _map(mp, mp.org_a, "leads", f"?{filters}" if filters else "")
    gone = await _map(mp, mp.org_a, "leads",
                      "?unplaced=true" + (f"&{filters}" if filters else ""))
    placed, unplaced = _ids(mapped["points"]), _ids(gone["points"])
    assert mapped["mode"] == "points"
    assert placed | unplaced == listed
    assert not placed & unplaced
    assert mapped["total"] == len(listed)
    assert (mapped["with_point"], mapped["no_place"]) == (len(placed), len(unplaced))


async def test_r8_the_map_holds_the_records_of_the_list_for_an_owner_filter(mp, app_engine) -> None:
    made = await _seed_leads(mp, mp.org_a)
    with mp.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_leads SET owner_email = 'asha@example.test' "
                       "WHERE id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": [made["Asha Pune"]["id"], made["Nobody"]["id"]]})
    listed = await _list_ids(mp, mp.org_a, "leads", "&owner=asha@example.test")
    assert listed == {made["Asha Pune"]["id"], made["Nobody"]["id"]}
    mapped = await _map(mp, mp.org_a, "leads", "?owner=asha@example.test")
    assert _ids(mapped["points"]) == {made["Asha Pune"]["id"]}
    assert mapped["no_place"] == 1 and mapped["total"] == 2
    assert mapped["points"][0]["owner"] == "asha@example.test"


# ── 3. A second org ─────────────────────────────────────────────────────────


async def test_r8_a_second_org_never_appears(mp, app_engine, monkeypatch) -> None:
    from gateway.routes.crm import map_points

    mine = await _seed_leads(mp, mp.org_a, "A ")
    theirs = await _seed_leads(mp, mp.org_b, "B ")
    a = await _map(mp, mp.org_a, "leads")
    b = await _map(mp, mp.org_b, "leads")
    assert _ids(a["points"]) == {mine[n]["id"] for n in mine if n != "Nobody"}
    assert _ids(b["points"]) == {theirs[n]["id"] for n in theirs if n != "Nobody"}
    assert not _ids(a["points"]) & _ids(b["points"])
    assert a["total"] == b["total"] == 5
    # Bubbles too.
    monkeypatch.setattr(map_points, "BUBBLE_ABOVE", 2)
    bubbled = await _map(mp, mp.org_a, "leads", "?zoom=2")
    assert bubbled["mode"] == "bubbles"
    assert sum(x["count"] for x in bubbled["bubbles"]) == 4


async def test_r8_a_lead_point_carries_its_lead_source(mp, app_engine) -> None:
    await _seed_leads(mp, mp.org_a)
    with mp.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_leads SET lead_source = ' Web ' WHERE lead_name = 'Asha Pune'"))
    got = {p["name"]: p.get("lead_source") for p in (await _map(mp, mp.org_a, "leads"))["points"]}
    assert got["Asha Pune"] == "Web" and got["Ravi Blr"] is None


async def test_r8_a_colour_rank_follows_the_person_not_the_view(mp, app_engine) -> None:
    """CRX 11d-d: members by ``created_at``, then record owners who are not members."""
    made = await _seed_leads(mp, mp.org_a)
    owners = {"Asha Pune": "Zed@Example.Test", "Ravi Blr": "amy@example.test",
              "Meera Blr": "gone@zoho.test", "Dev Delhi": "zed@example.test"}
    with mp.admin_engine.begin() as c:
        for name, email in owners.items():
            c.execute(text("UPDATE crm_leads SET owner_email = :e, lead_source = :s "
                           "WHERE id = CAST(:id AS uuid)"),
                      {"e": email, "s": "Web" if name == "Ravi Blr" else "walk in",
                       "id": made[name]["id"]})
        # zed joined before amy, so zed ranks first. The name order is the other way round.
        for email, day in (("zed@example.test", 1), ("amy@example.test", 2)):
            c.execute(text(
                "INSERT INTO app_user (organization_id, email, created_at) VALUES "
                "(CAST(:org AS uuid), :e, make_date(2001, 1, :d))"),
                {"org": mp.org_a, "e": email, "d": day})
    got = {p["name"]: p for p in (await _map(mp, mp.org_a, "leads"))["points"]}
    zed, amy = got["Asha Pune"]["owner_rank"], got["Ravi Blr"]["owner_rank"]
    assert (zed, amy) == (0, 1)
    assert got["Dev Delhi"]["owner_rank"] == zed, "case folds"
    assert got["Meera Blr"]["owner_rank"] > amy, "a record owner who is not a member comes last"
    # One filtered view holds amy only. amy keeps the rank.
    one = await _map(mp, mp.org_a, "leads", "?owner=amy@example.test")
    assert [p["owner_rank"] for p in one["points"]] == [amy]
    assert got["Ravi Blr"]["source_rank"] != got["Asha Pune"]["source_rank"]
    assert got["Asha Pune"]["source_rank"] == got["Dev Delhi"]["source_rank"]
    # A second org ranks its own people from 0.
    await _seed_leads(mp, mp.org_b, "B ")
    with mp.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_leads SET owner_email = 'zed-b@zoho.test' "
                       "WHERE lead_name = 'B Asha Pune'"))
    theirs = {p["name"]: p for p in (await _map(mp, mp.org_b, "leads"))["points"]}
    members_b = theirs["B Asha Pune"]["owner_rank"]
    with mp.admin_engine.begin() as c:
        count_b = c.execute(text("SELECT count(*) FROM app_user WHERE organization_id = "
                                 "CAST(:org AS uuid)"), {"org": mp.org_b}).scalar_one()
    assert members_b == count_b, "no member or owner of org A counts in org B"


# ── 4. Bubbles ──────────────────────────────────────────────────────────────


async def test_r8_past_the_limit_the_answer_is_bubbles_that_equal_the_list(
        mp, app_engine, monkeypatch) -> None:
    from gateway.routes.crm import map_points

    await _seed_leads(mp, mp.org_a)
    monkeypatch.setattr(map_points, "BUBBLE_ABOVE", 3)
    whole = await _map(mp, mp.org_a, "leads", "?zoom=2")
    assert whole["mode"] == "bubbles" and whole["points"] == [] and whole["limit"] == 3
    assert whole["in_view"] == whole["with_point"] == 4
    assert sum(b["count"] for b in whole["bubbles"]) == 4
    # A view over Karnataka: the bubbles equal the list with the same filter.
    karnataka = "?zoom=2&bbox=74,11,79,19"
    held = await _map(mp, mp.org_a, "leads", karnataka)
    listed = await _ok(mp, mp.org_a, "GET", "/crm/leads?place.state=Karnataka&page_size=100")
    assert held["in_view"] == listed["total"] == 2
    # Two in view is under the limit: the view is points, and they are the list.
    assert held["mode"] == "points"
    assert _ids(held["points"]) == _ids(listed["rows"])
    # Lower the limit again: the bubbles of the same view add up to the same count.
    monkeypatch.setattr(map_points, "BUBBLE_ABOVE", 1)
    again = await _map(mp, mp.org_a, "leads", karnataka)
    assert again["mode"] == "bubbles"
    assert sum(b["count"] for b in again["bubbles"]) == listed["total"]
    # Zoomed in far enough, each bubble is one record.
    close = await _map(mp, mp.org_a, "leads", "?zoom=18&bbox=74,11,79,19")
    assert sorted(b["count"] for b in close["bubbles"]) == [1, 1]


async def test_r8_in_bubble_mode_the_list_of_the_view_pages_and_agrees_with_the_bubbles(
        mp, app_engine, monkeypatch) -> None:
    """11d-b: the bubbles and the in-view pages hold the same records, with and without a filter."""
    from gateway.routes.crm import map_points

    await _seed_leads(mp, mp.org_a)
    monkeypatch.setattr(map_points, "BUBBLE_ABOVE", 1)
    monkeypatch.setattr(map_points, "UNPLACED_LIMIT", 1)
    for filters in ("", "&place.state=Karnataka"):
        view = f"?zoom=2&bbox=60,5,90,30{filters}"
        bubbled = await _map(mp, mp.org_a, "leads", view)
        assert bubbled["mode"] == "bubbles"
        pages, offset = [], 0
        while offset < bubbled["in_view"]:
            page = await _map(mp, mp.org_a, "leads", f"{view}&inview=true&offset={offset}")
            assert page["mode"] == "inview" and page["in_view"] == bubbled["in_view"]
            assert page["points"], "a page inside the count is never empty"
            pages += [p["id"] for p in page["points"]]
            offset += len(page["points"])
        assert len(pages) == len(set(pages)) == sum(b["count"] for b in bubbled["bubbles"])
        listed = await _ok(mp, mp.org_a, "GET", f"/crm/leads?page_size=100{filters}")
        placed = {r["id"] for r in listed["rows"]} & set(pages)
        assert set(pages) == placed, "every in-view record is a record of the list"
    # Past the last record the page is empty, and a box outside holds none.
    assert (await _map(mp, mp.org_a, "leads", "?zoom=2&bbox=60,5,90,30&inview=true&offset=50"))["points"] == []
    far = await _map(mp, mp.org_a, "leads", "?zoom=2&bbox=-60,-30,-50,-20&inview=true")
    assert far["points"] == [] and far["in_view"] == 0


async def test_r8_a_box_across_the_antimeridian_holds_both_sides(
        mp, app_engine, monkeypatch) -> None:
    await _seed_leads(mp, mp.org_a)
    with mp.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_leads SET lng = 179.5, lat = 10 WHERE lead_name = 'Asha Pune'"))
        c.execute(text("UPDATE crm_leads SET lng = -179.5, lat = 10 WHERE lead_name = 'Ravi Blr'"))
    both = await _map(mp, mp.org_a, "leads", "?bbox=170,0,-170,20")
    assert {p["name"] for p in both["points"]} == {"Asha Pune", "Ravi Blr"}
    assert both["in_view"] == 2


# ── 5. Two currencies ───────────────────────────────────────────────────────


async def test_r8_two_currencies_are_never_added(mp, app_engine, monkeypatch) -> None:
    from gateway.routes.crm import map_points

    company = await _ok(mp, mp.org_a, "POST", "/crm/organizations", {
        "name": "Acme Pune", "place": {"pin": PUNE}}, code=201)
    for name, amount, currency in (("One", 100, "INR"), ("Two", 50, "INR"), ("Three", 7, "USD")):
        await _ok(mp, mp.org_a, "POST", "/crm/deals", {
            "name": name, "company_id": company["id"], "amount": amount,
            "currency": currency}, code=201)
    monkeypatch.setattr(map_points, "BUBBLE_ABOVE", 1)
    held = await _map(mp, mp.org_a, "deals", "?zoom=3")
    assert held["mode"] == "bubbles"
    assert len(held["bubbles"]) == 1
    bubble = held["bubbles"][0]
    assert bubble["count"] == 3
    assert bubble["totals"] == {"INR": 150.0, "USD": 7.0}
    # A point carries its own currency.
    monkeypatch.setattr(map_points, "BUBBLE_ABOVE", 100)
    pins = (await _map(mp, mp.org_a, "deals"))["points"]
    assert sorted((p["amount"], p["currency"]) for p in pins) == [
        (7.0, "USD"), (50.0, "INR"), (100.0, "INR")]


# ── 6. A deal ───────────────────────────────────────────────────────────────


async def test_r8_a_deal_takes_its_company_then_its_primary_contact(mp, app_engine) -> None:
    company = await _ok(mp, mp.org_a, "POST", "/crm/organizations", {
        "name": "Acme Pune", "place": {"pin": PUNE}}, code=201)
    bare = await _ok(mp, mp.org_a, "POST", "/crm/organizations", {"name": "Bare"}, code=201)
    contact = await _ok(mp, mp.org_a, "POST", "/crm/contacts", {
        "first_name": "Ravi", "place": {"pin": BENGALURU}}, code=201)
    by_company = await _ok(mp, mp.org_a, "POST", "/crm/deals", {
        "name": "By company", "company_id": company["id"]}, code=201)
    by_contact = await _ok(mp, mp.org_a, "POST", "/crm/deals", {
        "name": "By contact", "company_id": bare["id"]}, code=201)
    nowhere = await _ok(mp, mp.org_a, "POST", "/crm/deals", {"name": "Nowhere"}, code=201)
    with mp.admin_engine.begin() as c:
        for deal in (by_company, by_contact):
            c.execute(text(
                "INSERT INTO crm_deal_contacts (organization_id, deal_id, contact_id, is_primary) "
                "VALUES (CAST(:o AS uuid), CAST(:d AS uuid), CAST(:c AS uuid), true)"),
                {"o": mp.org_a, "d": deal["id"], "c": contact["id"]})
    held = await _map(mp, mp.org_a, "deals")
    by_id = {p["id"]: p for p in held["points"]}
    assert set(by_id) == {by_company["id"], by_contact["id"]}
    assert by_id[by_company["id"]]["from"] == "company"
    assert 18 < by_id[by_company["id"]]["lat"] < 19
    assert by_id[by_contact["id"]]["from"] == "contact"
    assert 12 < by_id[by_contact["id"]]["lat"] < 14
    assert by_id[by_company["id"]]["kind"] == "open"
    assert held["no_place"] == 1
    gone = await _map(mp, mp.org_a, "deals", "?unplaced=true")
    assert _ids(gone["points"]) == {nowhere["id"]}


async def test_r8_a_deal_with_two_contacts_takes_the_primary_one(mp, app_engine) -> None:
    bare = await _ok(mp, mp.org_a, "POST", "/crm/organizations", {"name": "Bare"}, code=201)
    primary = await _ok(mp, mp.org_a, "POST", "/crm/contacts", {
        "first_name": "Primary", "place": {"pin": BENGALURU}}, code=201)
    other = await _ok(mp, mp.org_a, "POST", "/crm/contacts", {
        "first_name": "Other", "place": {"pin": DELHI}}, code=201)
    deal = await _ok(mp, mp.org_a, "POST", "/crm/deals", {
        "name": "Two contacts", "company_id": bare["id"]}, code=201)
    with mp.admin_engine.begin() as c:
        for contact, primary_flag in ((primary, True), (other, False)):
            c.execute(text(
                "INSERT INTO crm_deal_contacts (organization_id, deal_id, contact_id, is_primary) "
                "VALUES (CAST(:o AS uuid), CAST(:d AS uuid), CAST(:c AS uuid), :p)"),
                {"o": mp.org_a, "d": deal["id"], "c": contact["id"], "p": primary_flag})
    point = (await _map(mp, mp.org_a, "deals"))["points"][0]
    assert point["from"] == "contact" and 12 < point["lat"] < 14, point
    assert point["contact_id"] == primary["id"] and point["company_id"] == bare["id"]


async def test_r8_a_contact_takes_its_own_point_then_its_company(mp, app_engine) -> None:
    company = await _ok(mp, mp.org_a, "POST", "/crm/organizations", {
        "name": "Acme Pune", "place": {"pin": PUNE}}, code=201)
    own = await _ok(mp, mp.org_a, "POST", "/crm/contacts", {
        "first_name": "Own", "company_id": company["id"], "place": {"pin": BENGALURU}}, code=201)
    via = await _ok(mp, mp.org_a, "POST", "/crm/contacts", {
        "first_name": "Via", "company_id": company["id"]}, code=201)
    lone = await _ok(mp, mp.org_a, "POST", "/crm/contacts", {"first_name": "Lone"}, code=201)
    held = await _map(mp, mp.org_a, "contacts")
    by_id = {p["id"]: p for p in held["points"]}
    assert set(by_id) == {own["id"], via["id"]}
    assert by_id[own["id"]]["from"] == "own" and 12 < by_id[own["id"]]["lat"] < 14
    assert by_id[via["id"]]["from"] == "company" and 18 < by_id[via["id"]]["lat"] < 19
    assert by_id[via["id"]]["company_id"] == company["id"]
    assert held["no_place"] == 1
    assert _ids((await _map(mp, mp.org_a, "contacts", "?unplaced=true"))["points"]) == {lone["id"]}


async def test_r8_the_no_place_list_pages(mp, app_engine, monkeypatch) -> None:
    from gateway.routes.crm import map_points

    monkeypatch.setattr(map_points, "UNPLACED_LIMIT", 2)
    for i in range(5):
        await _lead(mp, mp.org_a, f"Nowhere {i}")
    first = await _map(mp, mp.org_a, "leads", "?unplaced=true")
    second = await _map(mp, mp.org_a, "leads", "?unplaced=true&offset=2")
    third = await _map(mp, mp.org_a, "leads", "?unplaced=true&offset=4")
    got = [p["id"] for page in (first, second, third) for p in page["points"]]
    assert [len(first["points"]), len(second["points"]), len(third["points"])] == [2, 2, 1]
    assert len(set(got)) == 5 and first["no_place"] == 5


# ── 7. No place ─────────────────────────────────────────────────────────────


async def test_r8_the_chip_counts_the_records_with_no_point(mp, app_engine) -> None:
    made = await _seed_leads(mp, mp.org_a)
    # A state with no point is a place, and still a record with no point.
    with mp.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_leads SET lat = NULL, lng = NULL WHERE lead_name = 'Dev Delhi'"))
    held = await _map(mp, mp.org_a, "leads")
    assert held["no_place"] == 2 and held["with_point"] == 3
    gone = await _map(mp, mp.org_a, "leads", "?unplaced=true")
    assert gone["mode"] == "unplaced"
    assert _ids(gone["points"]) == {made["Nobody"]["id"], made["Dev Delhi"]["id"]}


# ── 8. Off ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("entity", ["leads", "deals", "contacts", "organizations"])
async def test_r8_off_the_flag_each_route_is_a_404(mp, app_engine, monkeypatch, entity) -> None:
    assert (await _call(mp, _member(mp.org_a), "GET", f"/crm/map/{entity}")).status_code == 200
    _map_flag(monkeypatch, "")
    assert (await _call(mp, _member(mp.org_a), "GET", f"/crm/map/{entity}")).status_code == 404
    _map_flag(monkeypatch, "*")
    _places_flag(monkeypatch, "")
    assert (await _call(mp, _member(mp.org_a), "GET", f"/crm/map/{entity}")).status_code == 404


async def test_r8_a_mirror_crm_has_no_map(mp, app_engine) -> None:
    with mp.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = "
                       "CAST(:o AS uuid)"), {"o": mp.org_a})
    assert (await _call(mp, _member(mp.org_a), "GET", "/crm/map/leads")).status_code == 404


# ── 9. A bad box ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("query", ["bbox=1,2,3", "bbox=a,b,c,d", "bbox=0,50,10,40",
                                   "bbox=0,0,200,10", "zoom=40", "bbox=nan,0,1,1"])
async def test_r8_a_bad_view_is_a_422(mp, app_engine, query) -> None:
    res = await _call(mp, _member(mp.org_a), "GET", f"/crm/map/leads?{query}")
    assert res.status_code == 422, res.text
